# Hubz for Odoo

Free Odoo modules that connect Odoo to [Hubz](https://hubz.vn), the shared Zalo inbox for teams: chat with customers on your team's personal Zalo numbers from the Odoo chatter, log Zalo messages on contacts, and send quotations and invoices by Zalo.

| Module | Name | Requires |
|---|---|---|
| `hubz_connector` | Hubz – Zalo for Odoo | Contacts, Discuss |
| `hubz_crm` | Hubz – Zalo in CRM | `hubz_connector`, CRM |
| `hubz_sale` | Hubz – Send Quotations by Zalo | `hubz_connector`, Sales |
| `hubz_account` | Hubz – Send Invoices by Zalo | `hubz_connector`, Invoicing |
| `hubz_helpdesk` | Hubz – Zalo Helpdesk Tickets | `hubz_connector`, Helpdesk (Enterprise) |

Branches `17.0`, `18.0`, `19.0` and `20.0` match the Odoo versions. Community and Enterprise are supported; `hubz_helpdesk` needs Enterprise.

## Installation

1. Copy the module folders into your Odoo addons path and update the Apps list.
2. Install **Hubz – Zalo for Odoo**. The CRM, Sales and Invoicing modules install automatically when those apps are installed.
3. In Hubz (app.hubz.vn), the account owner creates an integration key under Admin › Integrations.
4. In Odoo, go to Settings › Hubz, enter the key and click **Save and test connection**.

A Hubz account is required: start a 14-day free trial at https://hubz.vn, no card needed.

## Support

Email hotro@hubz.vn · https://hubz.vn

Hubz is not a product of Zalo or VNG, and is not affiliated with Odoo S.A.

## License

LGPL-3.0 or later. See `LICENSE`.
