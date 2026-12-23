from odoo import _, fields, models
from odoo.exceptions import UserError

from .dpp_api import DppToolClient

SECTORS = [
    ("textiles", "Textiles"),
    ("electronics", "Electronics"),
    ("furniture", "Furniture"),
    ("construction", "Construction products"),
    ("other", "Other"),
]


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    dpp_tool_api_key = fields.Char(
        string="DPP-Tool API key", config_parameter="dpp_tool.api_key",
        help="Key of your DPP-Tool account, with write access.")
    dpp_tool_consent = fields.Boolean(
        string="Allow this database to send product data to DPP-Tool",
        config_parameter="dpp_tool.consent")
    dpp_tool_sector = fields.Selection(
        SECTORS, string="Sector of the passports", default="other",
        config_parameter="dpp_tool.sector")
    dpp_tool_manufacturer_name = fields.Char(
        string="Manufacturer name", config_parameter="dpp_tool.manufacturer_name",
        help="Shown on the passports. Left empty, the company name is used.")
    dpp_tool_prefix = fields.Char(
        string="Reference prefix", config_parameter="dpp_tool.prefix",
        help="Start of the technical reference of each passport (default: odoo). "
             "Use a different prefix for each database linked to the same DPP-Tool account.")

    def action_dpp_tool_test(self):
        self.ensure_one()
        key = (self.dpp_tool_api_key or "").strip()
        if not key:
            raise UserError(_("Enter the API key first."))
        base = self.env["ir.config_parameter"].sudo().get_param("dpp_tool.api_base")
        # The key is the only thing transmitted by this test: no product data.
        result = DppToolClient(key, base).me()
        if not result.ok:
            raise UserError(self.env["product.template"]._dpp_tool_message(result))
        scope = (result.data.get("key") or {}).get("scope")
        if scope == "read":
            message, kind = _("Connected, but this key is read-only: passports cannot be created with it."), "warning"
        elif result.data.get("over_limit"):
            message, kind = _("Connected, but the DPP-Tool account is over its plan limit: updates are paused."), "warning"
        else:
            message, kind = _("Connected to DPP-Tool (plan: %s).", result.data.get("plan") or "?"), "success"
        return {
            "type": "ir.actions.client", "tag": "display_notification",
            "params": {"title": "DPP-Tool", "message": message, "type": kind, "sticky": False},
        }
