"""Thin client for the DPP-Tool REST API. No Odoo import: unit-testable alone."""
import requests

DEFAULT_BASE = "https://dpp-tool.com/api"
USER_AGENT = "DPP-Tool-for-Odoo/1.0"
# Outcomes worth another attempt later (the product stays in the queue).
RETRYABLE = ("network", "server_error", "rate_limited", "idempotency_in_progress")


class DppToolResult:
    def __init__(self, ok, status=0, code="", data=None, retry_after=0):
        self.ok = ok
        self.status = status
        self.code = code
        self.data = data or {}
        self.retry_after = retry_after

    @property
    def retryable(self):
        return not self.ok and self.code in RETRYABLE


def safe_base(base):
    """Only https, or a local test server, is accepted as API address."""
    base = (base or "").strip().rstrip("/")
    if base.startswith("https://"):
        return base
    for local in ("http://localhost", "http://127.0.0.1", "http://host.docker.internal"):
        if base == local or base.startswith(local + ":") or base.startswith(local + "/"):
            return base
    return DEFAULT_BASE


class DppToolClient:
    def __init__(self, key, base=None, timeout=15, session=None):
        self.key = (key or "").strip()
        self.base = safe_base(base)
        self.timeout = timeout
        self.session = session or requests

    def _call(self, method, path, payload=None):
        headers = {
            "Authorization": "Bearer %s" % self.key,
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        try:
            resp = self.session.request(
                method, self.base + path, json=payload, headers=headers,
                timeout=self.timeout, allow_redirects=False,
            )
        except requests.RequestException:
            return DppToolResult(False, code="network")
        try:
            data = resp.json()
            if not isinstance(data, dict):
                data = {}
        except ValueError:
            data = {}
        status = resp.status_code
        if 200 <= status < 300:
            return DppToolResult(True, status, data=data)
        code = data.get("code") or ""
        if not code:
            code = {401: "authentication_required", 403: "forbidden", 404: "not_found",
                    409: "conflict", 429: "rate_limited"}.get(status, "")
        if not code:
            code = "server_error" if status >= 500 else "invalid_request"
        retry_after = 0
        if status == 429:
            try:
                retry_after = int(resp.headers.get("Retry-After") or data.get("retry_after") or 60)
            except (TypeError, ValueError):
                retry_after = 60
        return DppToolResult(False, status, code, data, retry_after)

    def me(self):
        return self._call("GET", "/me")

    def upsert_product(self, payload):
        """Create the passport, or update the one holding the same external_ref."""
        body = dict(payload)
        body["on_conflict"] = "update"
        return self._call("POST", "/products", body)
