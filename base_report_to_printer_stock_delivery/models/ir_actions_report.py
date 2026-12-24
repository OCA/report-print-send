# Copyright 2026 Tom Blauwendraat
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

from odoo import api, models
from odoo.exceptions import UserError

from odoo.addons.base_report_to_printer.models.ir_actions_report import (
    _get_printer_doc_format,
)

STOCK_DELIVERY_REPORT_NAMES = frozenset(
    {
        "stock_delivery.report_shipping_labels",
        "stock_delivery.report_shipping_docs",
    }
)


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    def _stock_delivery_report(self, report_ref):
        """Resolve report configuration through Odoo's sudo lookup.

        ``_get_report`` preserves the caller's user and context. Attachment
        searches must use the caller's recordset instead of this sudo record.
        """
        return self._get_report(report_ref)

    def _stock_delivery_oca_behaviour(self):
        """Return the options for a fully configured OCA server action.

        Native stock_delivery printing remains the fallback unless both direct
        printing and a printer are configured. Backend exception markers also
        leave the job to the native fallback path.
        """
        self.ensure_one()
        if self.report_name not in STOCK_DELIVERY_REPORT_NAMES:
            return {}
        behaviour = self.behaviour()
        if (
            behaviour.get("action") != "server"
            or not behaviour.get("printer")
            or behaviour.get("printer_exception")
        ):
            return {}
        return behaviour

    def _stock_delivery_oca_takeover(self):
        """Return OCA options only when server-side takeover is active."""
        if self.env.context.get("force_print_to_client"):
            return {}
        return self._stock_delivery_oca_behaviour()

    def _get_stock_delivery_pdf_attachments(self, report, res_ids):
        """Return validated chatter attachments and their decoded contents.

        ``self`` supplies the caller's environment for the attachment search;
        ``report`` is the sudo configuration record resolved by ``_get_report``.
        """
        report.ensure_one()
        if isinstance(res_ids, int):
            res_ids = [res_ids]
        attachments = self.get_reports_from_chatter(report.report_name, res_ids)
        if not attachments:
            raise UserError(
                self.env._(
                    "No shipping documents were found for report '%(name)s'.",
                    name=report.name,
                )
            )

        # stock_delivery returns a recordset, but normalize its empty-list
        # variant and any customized implementations before using ORM methods.
        attachments = self.env["ir.attachment"].browse(
            [attachment.id for attachment in attachments]
        )
        unsupported = attachments.filtered(
            lambda attachment: attachment.mimetype != "application/pdf"
        )
        if unsupported:
            raise UserError(
                self.env._(
                    "The OCA stock delivery integration supports only PDF "
                    "attachments. Unsupported documents: %(documents)s",
                    documents=", ".join(unsupported.mapped("name")),
                )
            )

        contents = {attachment.id: attachment.raw.content for attachment in attachments}
        empty_names = [
            attachment.name for attachment in attachments if not contents[attachment.id]
        ]
        if empty_names:
            raise UserError(
                self.env._(
                    "The following shipping documents are empty: %(documents)s",
                    documents=", ".join(empty_names),
                )
            )
        return attachments, contents

    def _print_stock_delivery_pdf_attachments(self, attachments, contents, behaviour):
        """Submit one OCA print job per attachment after validation."""
        self.ensure_one()
        options = dict(behaviour)
        printer = options.pop("printer")
        options.pop("printer_exception", None)
        printer.ensure_one()
        doc_format = _get_printer_doc_format(self.report_type)
        for attachment in attachments:
            printer.print_document(
                self,
                contents[attachment.id],
                doc_format=doc_format,
                title=attachment.name,
                res_ids=[attachment.res_id] if attachment.res_id else [],
                **options,
            )
        return True

    @api.model
    def print_action_for_report_name(self, report_name):
        """Leave shipping reports to native client handlers without takeover."""
        report = self._get_report_from_name(report_name)
        if not report or report.report_name not in STOCK_DELIVERY_REPORT_NAMES:
            return super().print_action_for_report_name(report_name)

        # _get_report_from_name() resets the context to language/timezone/UID.
        # Re-resolve with the caller's company and action context before reading
        # company-dependent behaviour. Printer exceptions go to native handlers.
        report = self._stock_delivery_report(report_name)
        behaviour = report.behaviour()
        printer = behaviour["printer"]
        result = {
            "action": behaviour["action"],
            "printer_name": printer.name,
            "printer_id": printer.id,
            "backend": printer.backend,
        }
        if not report._stock_delivery_oca_takeover():
            result["action"] = "client"
        return result

    @api.model
    def get_print_jobs(self, report_name, docids, data):
        """Suppress native jobs only when OCA actively takes over."""
        report = self._stock_delivery_report(report_name)
        if report._stock_delivery_oca_takeover():
            return []
        # Native stock_delivery reads printers and attachments from self. Give
        # it the resolved record in the caller's environment, not the sudo one.
        native_report = report.with_env(self.env)
        return super(IrActionsReport, native_report).get_print_jobs(
            report_name, docids, data
        )

    def print_document(self, record_ids, data=None):
        """Print every matching chatter PDF during active OCA takeover.

        Native shipping printing is client-side and has no ``print_document``
        implementation. Returning False without takeover avoids submitting a
        job through base_report_to_printer's generic direct-print fallback.
        """
        report = self._stock_delivery_report(self)
        if report.report_name not in STOCK_DELIVERY_REPORT_NAMES:
            return super().print_document(record_ids, data=data)
        behaviour = report._stock_delivery_oca_takeover()
        if not behaviour:
            return False
        attachments, contents = self._get_stock_delivery_pdf_attachments(
            report, record_ids
        )
        return report._print_stock_delivery_pdf_attachments(
            attachments, contents, behaviour
        )

    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        """Render chatter PDFs without requiring a native printer record.

        Direct OCA printing is handled by ``print_document``. This render path
        prints only when OCA's normal automatic-render rules allow it, and
        retains stock_delivery's first-PDF result for download compatibility.
        """
        report = self._stock_delivery_report(report_ref)
        behaviour = report._stock_delivery_oca_behaviour()
        if not behaviour:
            return super()._render_qweb_pdf(report_ref, res_ids=res_ids, data=data)

        attachments, contents = self._get_stock_delivery_pdf_attachments(
            report, res_ids or []
        )
        if not self.env.context.get(
            "must_skip_send_to_printer"
        ) and not self.env.context.get("force_print_to_client"):
            report._print_stock_delivery_pdf_attachments(
                attachments, contents, behaviour
            )
        first_attachment = attachments[0]
        return contents[first_attachment.id], "pdf"
