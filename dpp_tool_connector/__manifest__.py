{
    "name": "DPP-Tool Connector",
    "summary": "Digital product passports (EU ESPR) created from your products with a DPP-Tool account",
    "description": """
DPP-Tool Connector
==================
Creates and updates digital product passports from Odoo products and stores
the passport link on each product.

External service
----------------
This module needs DPP-Tool (dpp-tool.com), an external web service. API access
requires a paid DPP-Tool subscription, taken separately from this module.

Data sent to DPP-Tool
---------------------
Nothing is sent until an administrator ticks the consent box in the settings.
After that, and only for the products a user chooses to send, the module
transmits: product name, internal reference, barcode, sales description,
weight, the sector and manufacturer name entered in the settings, and a
technical reference made of a prefix and the Odoo product id. No customer,
order, price, stock or user data is sent.

Without a key, with an invalid key or after the subscription has ended, the
module stays installed and every passport link already stored on a product
remains readable and editable.
""",
    "version": "17.0.1.0.0",
    "category": "Inventory/Inventory",
    "author": "DPP-Tool",
    "website": "https://dpp-tool.com",
    "support": "contact@dpp-tool.com",
    "license": "LGPL-3",
    "depends": ["product"],
    "external_dependencies": {"python": ["requests"]},
    "data": [
        "data/ir_cron.xml",
        "data/ir_actions_server.xml",
        "views/product_template_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "images": ["static/description/main_screenshot.png"],
    "installable": True,
    "application": False,
}
