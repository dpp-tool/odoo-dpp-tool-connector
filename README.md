# DPP-Tool Connector for Odoo

Odoo 19 module that creates and updates digital product passports from Odoo products with a
[DPP-Tool](https://dpp-tool.com) account, and stores the passport link on each product.

- **Free module, external service.** DPP-Tool is a web service operated outside Odoo. Sending products needs an
  API key of a DPP-Tool account, and API access requires a paid DPP-Tool subscription.
- **Nothing is sent without consent.** An administrator ticks a consent box in *Settings > DPP-Tool* first.
- **Your data stays yours.** The module installs and runs without a key. With a missing, invalid or expired key,
  or after the subscription has ended, nothing is blocked, hidden or deleted: the passport links stored on your
  products stay readable and editable.

## What is sent

Only for the products a user chooses to send (button on the product, action on the product list): product name,
internal reference, barcode (when it is a valid GTIN), sales description, weight, the sector and manufacturer name
entered in the settings, and a technical reference made of a prefix and the Odoo product id.
No customer, order, price, stock or user data. The connection test transmits the API key only.
Privacy policy: https://dpp-tool.com/en/privacy/

## Install

Copy the `dpp_tool_connector` folder into your addons path, update the apps list and install
"DPP-Tool Connector". It depends on the `product` module only.

1. *Settings > DPP-Tool*: read the list of data sent, tick the consent box.
2. Paste the API key (write access) and test the connection.
3. Choose the sector, and the manufacturer name if it differs from the company name.
4. On a product, open the "Digital product passport" tab and press "Create or update the passport".

Beyond twenty products at once, or when the service cannot be reached, products wait in a queue that a
scheduled action works through.

## Limits of version 1

One passport per product template (variants do not get their own passport); no image, document or custom field;
no battery passport per serial number; no automatic sending when a product is saved. The module transmits what
you enter: it does not check or guarantee regulatory compliance.

## Tests

`./docker-test.sh test` installs the module on a throw-away Odoo 19 with PostgreSQL 16 and runs its tests.

## Licence and support

LGPL-3. Support: contact@dpp-tool.com
