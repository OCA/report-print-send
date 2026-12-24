This module connects Odoo 20's native `stock_delivery` shipping-label and
shipping-document report actions to `base_report_to_printer`.

The native reports collect carrier documents from the picking's chatter. This
glue module lets those documents be printed through any backend supported by
`base_report_to_printer`, instead of requiring a native ePOS or ZPL printer.

When the report's effective OCA behaviour is **Send to Printer**, an OCA
printer is configured, and no backend printer exception applies, the module:

- suppresses native `stock_delivery` print jobs and their printer-selection
  dialog;
- prints every matching PDF attachment through the configured OCA printer;
- bypasses the native requirement for a `printer.printer` record; and
- preserves the report's user, company, tray, and per-user printing rules.

For all other reports, or when OCA direct printing is not fully configured,
the native `stock_delivery` and `printer` behaviour is left unchanged. **Force
print to client** disables OCA server-side printing without disabling native
client jobs.
