1. Install this module and a `base_report_to_printer` backend, such as the
   backend used for your CUPS printers.
2. Configure the backend and import its printers into Odoo.
3. Activate developer mode and open **Settings > Technical > Actions >
   Reports**.
4. Open **Shipping Labels** and, if needed, **Shipping Documents**.
5. On the OCA **Print** tab, set **Default Behaviour** to **Send to Printer**
   and select the **Default Printer**. Configure trays or per-user overrides if
   required.
6. The native **Printers** field can be left empty when using this glue module.

The effective OCA behaviour must resolve to **Send to Printer** with a printer
and no backend printer exception. Otherwise the module preserves the native
`stock_delivery` behaviour, including for per-user client overrides. To use
native ePOS/ZPL printing instead, select **Send to Client** in OCA and configure
the native printers as usual.
