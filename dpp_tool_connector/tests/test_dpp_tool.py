from unittest.mock import patch

import requests

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged

from ..models import dpp_api


class FakeResponse:
    def __init__(self, status, data=None, headers=None):
        self.status_code = status
        self._data = data
        self.headers = headers or {}

    def json(self):
        if self._data is None:
            raise ValueError("no json")
        return self._data


OK_BODY = {"product_id": "p1", "passport_slug": "s", "passport_url": "https://dpp-tool.com/p/s",
           "qr_code_url": "https://dpp-tool.com/api/qrcode?slug=s", "version": 1, "action": "created"}


@tagged("post_install", "-at_install")
class TestDppTool(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.params = cls.env["ir.config_parameter"].sudo()
        cls.product = cls.env["product.template"].create({
            "name": "Wool jumper", "default_code": "WJ-1", "barcode": "4006381333931",
            "description_sale": "Warm.", "weight": 0.85,
        })

    def _allow(self, key="k_test"):
        self.params.set_param("dpp_tool.consent", "True")
        self.params.set_param("dpp_tool.api_key", key)

    def _calls(self, *responses):
        """Patch the HTTP layer; returns the mock (one response per call, last one repeated)."""
        queue = list(responses)

        def fake(method, url, **kwargs):
            item = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(item, Exception):
                raise item
            return item
        return patch.object(dpp_api.requests, "request", side_effect=fake)

    def test_nothing_sent_without_consent(self):
        self.params.set_param("dpp_tool.api_key", "k_test")
        with self._calls(FakeResponse(201, OK_BODY)) as http:
            with self.assertRaises(UserError):
                self.product.action_dpp_tool_sync()
            self.product.write({"dpp_tool_status": "queued"})
            self.env["product.template"]._cron_dpp_tool_sync()
        self.assertEqual(http.call_count, 0)
        self.assertEqual(self.product.dpp_tool_status, "queued")

    def test_nothing_sent_without_key(self):
        self.params.set_param("dpp_tool.consent", "True")
        with self._calls(FakeResponse(201, OK_BODY)) as http:
            with self.assertRaises(UserError):
                self.product.action_dpp_tool_sync()
        self.assertEqual(http.call_count, 0)

    def test_payload_and_success(self):
        self._allow()
        self.params.set_param("dpp_tool.sector", "textiles")
        self.params.set_param("dpp_tool.prefix", "shop a")
        with self._calls(FakeResponse(201, OK_BODY)) as http:
            self.product.action_dpp_tool_sync()
        self.assertEqual(http.call_count, 1)
        args, kwargs = http.call_args
        self.assertEqual(args, ("POST", "https://dpp-tool.com/api/products"))
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer k_test")
        self.assertEqual(kwargs["json"], {
            "external_ref": "shopa-%d" % self.product.id, "name": "Wool jumper",
            "manufacturer_name": self.env.company.name, "sector": "textiles", "model": "WJ-1",
            "gtin": "4006381333931", "description": "Warm.",
            "net_weight": {"value": 0.85, "unit": "kg"}, "on_conflict": "update",
        })
        self.assertEqual(self.product.dpp_tool_status, "synced")
        self.assertEqual(self.product.dpp_tool_passport_url, "https://dpp-tool.com/p/s")
        self.assertEqual(self.product.dpp_tool_product_id, "p1")
        self.assertFalse(self.product.dpp_tool_error)

    def test_invalid_barcode_not_sent_and_cleared_fields(self):
        self._allow()
        self.product.write({"barcode": "ABC-12", "description_sale": False, "weight": 0,
                            "dpp_tool_product_id": "p1"})
        payload = self.product._dpp_tool_payload()
        self.assertNotIn("gtin", payload)
        self.assertIsNone(payload["description"])
        self.assertIsNone(payload["net_weight"])

    def test_expired_key_keeps_links(self):
        """Hard rule of the Odoo store: a dead key never blocks, hides or deletes anything."""
        self._allow()
        self.product.write({"dpp_tool_passport_url": "https://dpp-tool.com/p/old", "dpp_tool_status": "synced"})
        for status, code in ((401, "authentication_required"), (403, "plan_required")):
            with self._calls(FakeResponse(status, {"error": "x", "code": code})):
                with self.assertRaises(UserError):
                    self.product.action_dpp_tool_sync()
            self.assertEqual(self.product.dpp_tool_passport_url, "https://dpp-tool.com/p/old")
            self.assertEqual(self.product.dpp_tool_status, "synced")
        # the product itself stays editable, and the link too
        self.product.write({"name": "Wool jumper 2", "dpp_tool_passport_url": "https://example.org/kept"})
        self.assertEqual(self.product.dpp_tool_passport_url, "https://example.org/kept")

    def test_refusal_is_reported_per_product(self):
        self._allow()
        body = {"error": "Validation failed", "code": "validation_failed", "details": {"name": "required"}}
        with self._calls(FakeResponse(400, body)):
            self.product.action_dpp_tool_sync()
        self.assertEqual(self.product.dpp_tool_status, "error")
        self.assertIn("name", self.product.dpp_tool_error)

    def test_network_failure_queues(self):
        self._allow()
        with self._calls(requests.ConnectionError("down")):
            self.product.action_dpp_tool_sync()
        self.assertEqual(self.product.dpp_tool_status, "queued")
        self.assertTrue(self.product.dpp_tool_error)

    def test_cron_sends_queue_and_stops_on_limit(self):
        self._allow()
        others = self.env["product.template"].create([{"name": "P%d" % i} for i in range(3)])
        (self.product | others).write({"dpp_tool_status": "queued"})
        limited = FakeResponse(429, {"code": "rate_limited", "retry_after": 30}, {"Retry-After": "30"})
        with self._calls(FakeResponse(201, OK_BODY), limited) as http:
            self.env["product.template"]._cron_dpp_tool_sync()
        self.assertEqual(http.call_count, 2)
        statuses = sorted((self.product | others).mapped("dpp_tool_status"))
        self.assertEqual(statuses, ["queued", "queued", "queued", "synced"])

    def test_cron_keeps_queue_when_key_is_refused(self):
        self._allow()
        self.product.write({"dpp_tool_status": "queued"})
        with self._calls(FakeResponse(401, {"code": "authentication_required"})):
            self.env["product.template"]._cron_dpp_tool_sync()
        self.assertEqual(self.product.dpp_tool_status, "queued")

    def test_cron_gives_up_after_max_attempts(self):
        self._allow()
        self.product.write({"dpp_tool_status": "queued", "dpp_tool_attempts": 5})
        with self._calls(FakeResponse(503, None)):
            self.env["product.template"]._cron_dpp_tool_sync()
        self.assertEqual(self.product.dpp_tool_status, "error")

    def test_overflow_is_queued(self):
        self._allow()
        many = self.env["product.template"].create([{"name": "M%d" % i} for i in range(23)])
        with self._calls(FakeResponse(200, dict(OK_BODY, action="updated"))) as http:
            many.action_dpp_tool_sync()
        self.assertEqual(http.call_count, 20)
        self.assertEqual(len(many.filtered(lambda p: p.dpp_tool_status == "queued")), 3)

    def test_copy_does_not_carry_the_passport(self):
        self.product.write({"dpp_tool_passport_url": "https://dpp-tool.com/p/s", "dpp_tool_product_id": "p1"})
        copy = self.product.copy()
        self.assertFalse(copy.dpp_tool_passport_url)
        self.assertFalse(copy.dpp_tool_product_id)

    def test_api_base_only_https_or_local(self):
        self.assertEqual(dpp_api.safe_base("http://evil.example/api"), dpp_api.DEFAULT_BASE)
        self.assertEqual(dpp_api.safe_base("http://localhost.evil.example"), dpp_api.DEFAULT_BASE)
        self.assertEqual(dpp_api.safe_base("http://localhost:8765/api/"), "http://localhost:8765/api")

    def test_connection_test(self):
        settings = self.env["res.config.settings"].create({"dpp_tool_api_key": "k_test"})
        me = {"plan": "pro", "key": {"scope": "write"}, "over_limit": False}
        with self._calls(FakeResponse(200, me)) as http:
            action = settings.action_dpp_tool_test()
        self.assertEqual(http.call_args[0], ("GET", "https://dpp-tool.com/api/me"))
        self.assertEqual(action["params"]["type"], "success")
        with self._calls(FakeResponse(401, {"code": "authentication_required"})):
            with self.assertRaises(UserError):
                settings.action_dpp_tool_test()
