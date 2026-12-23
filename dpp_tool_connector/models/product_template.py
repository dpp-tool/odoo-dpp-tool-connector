import re

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .dpp_api import DppToolClient

DIRECT_LIMIT = 20   # products sent while the user waits; beyond, they are queued
CRON_BATCH = 40     # products per scheduled run
MAX_ATTEMPTS = 6    # scheduled attempts before a queued product is marked in error
# Refusals that concern the account or the key, not the product being sent.
ACCOUNT_CODES = ("authentication_required", "plan_required", "read_only_key", "read_only_role", "account_over_limit")


class ProductTemplate(models.Model):
    _inherit = "product.template"

    dpp_tool_status = fields.Selection(
        [("queued", "Queued"), ("synced", "Up to date"), ("error", "Error")],
        string="Passport status", copy=False, readonly=True)
    dpp_tool_product_id = fields.Char(string="DPP-Tool identifier", copy=False, readonly=True)
    dpp_tool_passport_url = fields.Char(string="Passport link", copy=False)
    dpp_tool_qr_url = fields.Char(string="QR code link", copy=False)
    dpp_tool_error = fields.Char(string="Last passport error", copy=False, readonly=True)
    dpp_tool_synced_at = fields.Datetime(string="Passport sent on", copy=False, readonly=True)
    dpp_tool_attempts = fields.Integer(string="Passport sending attempts", copy=False, readonly=True)

    # ------------------------------------------------------------------ settings
    @api.model
    def _dpp_tool_param(self, name, default=""):
        return self.env["ir.config_parameter"].sudo().get_param("dpp_tool.%s" % name) or default

    @api.model
    def _dpp_tool_client(self):
        """Client, or None when the consent or the key is missing. Never raises."""
        if self._dpp_tool_param("consent") not in ("True", "true", "1"):
            return None
        key = self._dpp_tool_param("api_key").strip()
        if not key:
            return None
        return DppToolClient(key, self._dpp_tool_param("api_base"))

    # ------------------------------------------------------------------- mapping
    def _dpp_tool_external_ref(self):
        self.ensure_one()
        prefix = re.sub(r"[^A-Za-z0-9_.-]", "", self._dpp_tool_param("prefix", "odoo"))[:40] or "odoo"
        return "%s-%d" % (prefix, self.id)

    def _dpp_tool_payload(self):
        """Exactly what is transmitted for one product (listed in the settings page)."""
        self.ensure_one()
        company = self.company_id or self.env.company
        payload = {
            "external_ref": self._dpp_tool_external_ref(),
            "name": (self.name or "").strip()[:255],
            "manufacturer_name": (self._dpp_tool_param("manufacturer_name") or company.name or "").strip()[:255],
            "sector": self._dpp_tool_param("sector", "other"),
        }
        if self.default_code:
            payload["model"] = self.default_code.strip()[:255]
        barcode = re.sub(r"[\s-]", "", self.barcode or "")
        if barcode.isdigit() and len(barcode) in (8, 12, 13, 14):
            payload["gtin"] = barcode
        description = (self.description_sale or "").strip()
        if description:
            payload["description"] = description[:5000]
        elif self.dpp_tool_product_id:
            payload["description"] = None  # emptied since the last sending: clear it
        if self.weight and self.weight > 0:
            in_lbs = self.env["ir.config_parameter"].sudo().get_param("product.weight_in_lbs") == "1"
            payload["net_weight"] = {"value": round(self.weight, 4), "unit": "lb" if in_lbs else "kg"}
        elif self.dpp_tool_product_id:
            payload["net_weight"] = None
        return payload

    # ------------------------------------------------------------------ messages
    @api.model
    def _dpp_tool_message(self, result):
        details = result.data.get("details")
        messages = {
            "network": _("DPP-Tool could not be reached. Try again later."),
            "server_error": _("DPP-Tool answered with a server error. Try again later."),
            "rate_limited": _("Hourly request limit of the DPP-Tool account reached. Try again later."),
            "authentication_required": _("DPP-Tool does not recognise this API key."),
            "plan_required": _("The plan of this DPP-Tool account does not include API access."),
            "quota_reached": _("Product limit of the DPP-Tool plan reached: no new passport can be created."),
            "account_over_limit": _("The DPP-Tool account is over its plan limit: updates are paused."),
            "read_only_key": _("This API key is read-only. Use a key with write access."),
            "read_only_role": _("The user of this API key can only read the DPP-Tool account."),
            "ambiguous_match": _("Several DPP-Tool products have this reference: link the right one by hand in DPP-Tool."),
            "validation_failed": _("DPP-Tool refused the data: %s", details or result.data.get("error") or ""),
        }
        return messages.get(result.code) or _(
            "DPP-Tool refused the request (%(status)s): %(error)s",
            status=result.status, error=result.data.get("error") or result.code)

    # ---------------------------------------------------------------------- sync
    def _dpp_tool_sync_one(self, client):
        """Send one product. Returns the API result; the record holds the outcome."""
        self.ensure_one()
        result = client.upsert_product(self._dpp_tool_payload())
        if result.ok:
            vals = {
                "dpp_tool_status": "synced", "dpp_tool_error": False, "dpp_tool_attempts": 0,
                "dpp_tool_synced_at": fields.Datetime.now(),
            }
            data = result.data
            if data.get("product_id"):
                vals["dpp_tool_product_id"] = str(data["product_id"])
            # A draft has no passport yet: links already stored are left alone.
            if data.get("passport_url"):
                vals["dpp_tool_passport_url"] = data["passport_url"]
            if data.get("qr_code_url"):
                vals["dpp_tool_qr_url"] = data["qr_code_url"]
            self.write(vals)
        else:
            self.write({"dpp_tool_error": self._dpp_tool_message(result)[:500]})
        return result

    def action_dpp_tool_sync(self):
        """Button and list action: send the chosen products, queue the overflow."""
        self.check_access_rights("write")
        self.check_access_rule("write")
        if self._dpp_tool_param("consent") not in ("True", "true", "1"):
            raise UserError(_(
                "Nothing has been sent: an administrator must first allow the sending of product data "
                "in Settings > DPP-Tool."))
        client = self._dpp_tool_client()
        if not client:
            raise UserError(_("Nothing has been sent: enter the DPP-Tool API key in Settings > DPP-Tool."))
        now, later = self[:DIRECT_LIMIT], self[DIRECT_LIMIT:]
        done = failed = 0
        last_error = ""
        for index, product in enumerate(now):
            result = product._dpp_tool_sync_one(client)
            if result.ok:
                done += 1
                continue
            if result.retryable:
                # Service unavailable or limit reached: the rest waits in the queue.
                later |= now[index:]
                last_error = product.dpp_tool_error
                break
            if result.code in ACCOUNT_CODES:
                # The same refusal would hit every product: stop, change nothing on the products.
                raise UserError(product.dpp_tool_error)
            product.write({"dpp_tool_status": "error"})
            failed += 1
            last_error = product.dpp_tool_error
        if later:
            later.write({"dpp_tool_status": "queued", "dpp_tool_attempts": 0})
        parts = [_("%s passport(s) created or updated.", done)]
        if later:
            parts.append(_("%s product(s) queued: they are sent by the scheduled action.", len(later)))
        if failed:
            parts.append(_("%s product(s) refused.", failed))
        if last_error:
            parts.append(last_error)
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {
                "title": "DPP-Tool", "message": " ".join(parts),
                "type": "warning" if (failed or last_error) else "success", "sticky": bool(failed),
                "next": {"type": "ir.actions.client", "tag": "soft_reload"},
            },
        }

    @api.model
    def _cron_dpp_tool_sync(self):
        """Scheduled action: work through the queue. Silent without consent or key."""
        client = self._dpp_tool_client()
        if not client:
            return
        queued = self.search([("dpp_tool_status", "=", "queued")], limit=CRON_BATCH, order="write_date, id")
        for product in queued:
            result = product._dpp_tool_sync_one(client)
            if result.ok:
                continue
            if result.retryable:
                attempts = product.dpp_tool_attempts + 1
                product.write({"dpp_tool_attempts": attempts,
                               "dpp_tool_status": "error" if attempts >= MAX_ATTEMPTS else "queued"})
                break  # same cause for the next ones: wait for the next run
            if result.code in ACCOUNT_CODES:
                break  # key or account refused: the queue waits, nothing is marked in error
            product.write({"dpp_tool_status": "error"})
