Use the standard **Print > Shipping Labels** or **Print > Shipping Documents**
action on a picking. The module uses the same chatter-attachment selection as
`stock_delivery` and sends every matching PDF to the configured OCA printer.

The operation type's **Carrier Labels** and **Export Documents** options can
still trigger these report actions automatically. This module does not add a
separate attachment-creation trigger.

Notes and limitations:

- Only PDF attachments are supported by the OCA takeover. A batch containing
  non-PDF or empty attachments is rejected before any job is sent. Use the
  native printing path for ZPL or image labels.
- Every matching attachment is printed on each action, including older
  matching attachments on the picking. The module does not deduplicate labels.
- Direct OCA printing sends all matching PDFs. A render/download fallback
  returns the first matching PDF, matching the native `stock_delivery`
  behaviour.
- **Force print to client** suppresses OCA server-side printing and preserves
  native client jobs. When the OCA PDF path is active, it also returns the
  first matching PDF for download without requiring a native printer.
