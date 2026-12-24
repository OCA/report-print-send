# Copyright 2026 Tom Blauwendraat
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).

import base64
from unittest import mock

from odoo.exceptions import UserError
from odoo.tests.common import new_test_user

from odoo.addons.base_report_to_printer.tests.common import ReportToPrinterCommon

PRINT_DOCUMENT = (
    "odoo.addons.base_report_to_printer.models.printing_printer."
    "PrintingPrinter.print_document"
)
NATIVE_GET_PRINT_JOBS = (
    "odoo.addons.printer.models.ir_actions_report.IrActionsReport.get_print_jobs"
)
BASE_RENDER_QWEB_PDF = (
    "odoo.addons.base.models.ir_actions_report.IrActionsReport._render_qweb_pdf"
)


class TestStockDeliveryReport(ReportToPrinterCommon):
    def setUp(self):
        super().setUp()
        self.report = self.env.ref("stock_delivery.action_report_shipping_labels")
        self.printer = self.new_printer()
        self.picking_type = self.env["stock.picking.type"].search(
            [("code", "=", "outgoing")], limit=1
        )
        self.picking = self.env["stock.picking"].create(
            {"picking_type_id": self.picking_type.id}
        )
        self._enable_oca(self.report)

    def _enable_oca(self, report):
        report.write(
            {
                "property_printing_action_id": self.env.ref(
                    "base_report_to_printer.printing_action_1"
                ).id,
                "printing_printer_id": self.printer.id,
                "printer_ids": [(6, 0, [])],
            }
        )

    def _disable_oca(self, report):
        report.property_printing_action_id = self.env.ref(
            "base_report_to_printer.printing_action_2"
        )

    def _create_attachment(
        self, name, content, mimetype="application/pdf", picking=None
    ):
        picking = picking or self.picking
        return self.env["ir.attachment"].create(
            {
                "name": name,
                "type": "binary",
                "raw": content,
                "mimetype": mimetype,
                "res_model": "stock.picking",
                "res_id": picking.id,
                "company_id": picking.company_id.id,
            }
        )

    def _create_pdf(self, name, content, picking=None):
        return self._create_attachment(name, content, picking=picking)

    def test_print_document_prints_all_pdfs_without_native_printer(self):
        first = self._create_pdf("LabelShipping-sendcloud-1.pdf", b"%PDF-first")
        second = self._create_pdf("LabelShipping-sendcloud-2.pdf", b"%PDF-second")
        self.assertFalse(self.report.printer_ids)

        with mock.patch(PRINT_DOCUMENT, return_value=True) as print_document:
            result = self.report.print_document(self.picking.ids)

        self.assertTrue(result)
        self.assertEqual(print_document.call_count, 2)
        printed = {
            call.kwargs["title"]: call.args[1] for call in print_document.call_args_list
        }
        self.assertEqual(
            printed,
            {
                first.name: b"%PDF-first",
                second.name: b"%PDF-second",
            },
        )
        for call in print_document.call_args_list:
            self.assertEqual(call.args[0], self.report)
            self.assertEqual(call.kwargs["doc_format"], "qweb-pdf")
            self.assertEqual(call.kwargs["action"], "server")
            self.assertEqual(call.kwargs["res_ids"], [self.picking.id])
            self.assertFalse(call.kwargs["input_tray"])
            self.assertFalse(call.kwargs["output_tray"])

    def test_print_document_validates_all_attachments_before_printing(self):
        self._create_pdf("LabelShipping-sendcloud-1.pdf", b"%PDF-first")
        self._create_attachment(
            "LabelShipping-sendcloud-2.png", b"PNG", mimetype="image/png"
        )

        with (
            mock.patch(PRINT_DOCUMENT) as print_document,
            self.assertRaises(UserError),
        ):
            self.report.print_document(self.picking.ids)

        print_document.assert_not_called()

    def test_print_document_rejects_empty_attachment(self):
        self._create_pdf("LabelShipping-sendcloud-empty.pdf", b"")

        with (
            mock.patch(PRINT_DOCUMENT) as print_document,
            self.assertRaises(UserError),
        ):
            self.report.print_document(self.picking.ids)

        print_document.assert_not_called()

    def test_print_document_requires_an_attachment(self):
        with self.assertRaises(UserError):
            self.report.print_document(self.picking.ids)

    def test_get_print_jobs_suppresses_native_jobs_for_oca(self):
        native_printer = self.env["printer.printer"].create(
            {
                "name": "Native ZPL printer",
                "type": "zpl",
                "ip_address": "127.0.0.1",
            }
        )
        self.report.printer_ids = [(6, 0, native_printer.ids)]

        with mock.patch(NATIVE_GET_PRINT_JOBS) as native_get_print_jobs:
            jobs = self.report.get_print_jobs(
                self.report.report_name, self.picking.ids, {}
            )
            action = self.report.report_action(self.picking.ids, config=False)

        self.assertEqual(jobs, [])
        self.assertEqual(action["context"]["jobs"], [])
        native_get_print_jobs.assert_not_called()

    def test_get_print_jobs_preserves_native_behaviour_for_client(self):
        self._disable_oca(self.report)
        native_jobs = [{"type": "zpl", "report": "native"}]

        with mock.patch(
            NATIVE_GET_PRINT_JOBS, return_value=native_jobs
        ) as native_get_print_jobs:
            jobs = self.report.get_print_jobs(
                self.report.report_name, self.picking.ids, {}
            )

        self.assertEqual(jobs, native_jobs)
        native_get_print_jobs.assert_called_once()

    def test_per_user_client_override_preserves_native_behaviour(self):
        self.env["printing.report.xml.action"].create(
            {
                "report_id": self.report.id,
                "user_id": self.env.uid,
                "action": "client",
                "printer_id": self.printer.id,
            }
        )

        self.assertEqual(self.report._stock_delivery_oca_behaviour(), {})
        action = self.report.print_action_for_report_name(self.report.report_name)
        self.assertEqual(action["action"], "client")

    def test_render_qweb_pdf_skips_printing_without_native_printer(self):
        self._create_pdf("LabelShipping-sendcloud-1.pdf", b"%PDF-first")
        second = self._create_pdf("LabelShipping-sendcloud-2.pdf", b"%PDF-second")

        with mock.patch(PRINT_DOCUMENT) as print_document:
            content, doc_format = self.report.with_context(
                must_skip_send_to_printer=True
            )._render_qweb_pdf(self.report.report_name, self.picking.ids)

        self.assertEqual(content, b"%PDF-second")
        self.assertEqual(doc_format, "pdf")
        self.assertEqual(second.raw.content, content)
        print_document.assert_not_called()

    def test_render_qweb_pdf_prints_each_attachment_once(self):
        self._create_pdf("LabelShipping-sendcloud-1.pdf", b"%PDF-first")
        self._create_pdf("LabelShipping-sendcloud-2.pdf", b"%PDF-second")

        with mock.patch(PRINT_DOCUMENT, return_value=True) as print_document:
            content, doc_format = self.report._render_qweb_pdf(
                self.report.report_name, self.picking.ids
            )

        self.assertEqual(content, b"%PDF-second")
        self.assertEqual(doc_format, "pdf")
        self.assertEqual(print_document.call_count, 2)

    def test_force_print_to_client_returns_pdf_without_printing(self):
        self._create_pdf("LabelShipping-sendcloud-1.pdf", b"%PDF-first")
        report = self.report.with_context(force_print_to_client=True)

        with mock.patch(PRINT_DOCUMENT) as print_document:
            action = report.print_action_for_report_name(report.report_name)
            jobs = report.get_print_jobs(report.report_name, self.picking.ids, {})
            direct_result = report.print_document(self.picking.ids)
            content, doc_format = report._render_qweb_pdf(
                report.report_name, self.picking.ids
            )

        self.assertEqual(action["action"], "client")
        self.assertEqual(jobs, [])
        self.assertFalse(direct_result)
        self.assertEqual(content, b"%PDF-first")
        self.assertEqual(doc_format, "pdf")
        print_document.assert_not_called()

    def test_shipping_documents_report_uses_the_same_glue(self):
        report = self.env.ref("stock_delivery.action_report_shipping_docs")
        self._enable_oca(report)
        attachment = self._create_attachment(
            "ShippingDoc-sendcloud-Customs-1.pdf", b"%PDF-customs"
        )

        with mock.patch(PRINT_DOCUMENT, return_value=True) as print_document:
            result = report.print_document(self.picking.ids)

        self.assertTrue(result)
        print_document.assert_called_once()
        call = print_document.call_args
        self.assertEqual(call.args[0], report)
        self.assertEqual(call.args[1], b"%PDF-customs")
        self.assertEqual(call.kwargs["title"], attachment.name)
        self.assertEqual(call.kwargs["doc_format"], "qweb-pdf")

    def test_print_action_for_report_name_server_for_oca(self):
        action = self.report.print_action_for_report_name(self.report.report_name)

        self.assertEqual(action["action"], "server")
        self.assertEqual(action["printer_id"], self.printer.id)

    def test_print_document_backend_receives_pdf_bytes_and_format(self):
        attachment = self._create_pdf(
            "LabelShipping-sendcloud-backend.pdf", b"%PDF-backend"
        )
        captured = {}

        def capture_print_file(printer, file_name, report=None, **print_opts):
            with open(file_name, "rb") as stream:
                captured["content"] = stream.read()
            captured["printer"] = printer
            captured["report"] = report
            captured["options"] = print_opts

        self.patch(type(self.printer), "print_file", capture_print_file)

        self.assertTrue(self.report.print_document(self.picking.ids))
        self.assertEqual(captured["content"], b"%PDF-backend")
        self.assertEqual(captured["printer"], self.printer)
        self.assertEqual(captured["report"], self.report)
        self.assertEqual(captured["options"]["doc_format"], "qweb-pdf")
        self.assertEqual(captured["options"]["title"], attachment.name)
        self.assertEqual(captured["options"]["res_ids"], [self.picking.id])

    def test_client_override_does_not_direct_print(self):
        self.env["printing.report.xml.action"].create(
            {
                "report_id": self.report.id,
                "user_id": self.env.uid,
                "action": "client",
                "printer_id": self.printer.id,
            }
        )
        self._create_pdf("LabelShipping-sendcloud-client.pdf", b"%PDF-client")

        with mock.patch(PRINT_DOCUMENT) as print_document:
            result = self.report.print_document(self.picking.ids)

        self.assertFalse(result)
        print_document.assert_not_called()

    def test_printer_exception_leaves_native_client_path(self):
        native_jobs = [{"type": "zpl", "report": "native"}]
        behaviour = {
            "action": "server",
            "printer": self.printer,
            "printer_exception": True,
        }

        for force_client in (False, True):
            with self.subTest(force_client=force_client):
                report = self.report.with_context(force_print_to_client=force_client)
                with (
                    mock.patch.object(
                        type(self.report), "behaviour", return_value=behaviour
                    ),
                    mock.patch(
                        NATIVE_GET_PRINT_JOBS, return_value=native_jobs
                    ) as native_get_print_jobs,
                    mock.patch(PRINT_DOCUMENT) as print_document,
                ):
                    action = report.print_action_for_report_name(report.report_name)
                    jobs = report.get_print_jobs(
                        report.report_name, self.picking.ids, {}
                    )
                    direct_result = report.print_document(self.picking.ids)

                self.assertEqual(action["action"], "client")
                self.assertNotIn("printer_exception", action)
                self.assertEqual(jobs, native_jobs)
                self.assertFalse(direct_result)
                native_get_print_jobs.assert_called_once()
                print_document.assert_not_called()

    def test_routing_uses_caller_company_context(self):
        other_company = self.env["res.company"].create(
            {
                "name": "Other Routing Company",
                "currency_id": self.company.currency_id.id,
            }
        )
        self.report.with_company(
            other_company
        ).property_printing_action_id = self.env.ref(
            "base_report_to_printer.printing_action_2"
        )
        report = self.report.with_company(other_company)
        native_jobs = []

        with (
            mock.patch(
                NATIVE_GET_PRINT_JOBS, return_value=native_jobs
            ) as native_get_print_jobs,
            mock.patch(PRINT_DOCUMENT) as print_document,
        ):
            action = report.print_action_for_report_name(report.report_name)
            jobs = report.get_print_jobs(report.report_name, self.picking.ids, {})
            direct_result = report.print_document(self.picking.ids)

        self.assertEqual(action["action"], "client")
        self.assertEqual(jobs, native_jobs)
        self.assertFalse(direct_result)
        native_get_print_jobs.assert_called_once()
        print_document.assert_not_called()
        main_action = self.report.print_action_for_report_name(self.report.report_name)
        self.assertEqual(main_action["action"], "server")

    def test_force_print_to_client_preserves_native_zpl_jobs(self):
        native_printer = self.env["printer.printer"].create(
            {
                "name": "Native ZPL printer",
                "type": "zpl",
                "ip_address": "127.0.0.1",
            }
        )
        self.report.printer_ids = [(6, 0, native_printer.ids)]
        self._create_attachment(
            "LabelShipping-sendcloud-1.zpl",
            b"^XA^XZ",
            mimetype="text/plain",
        )
        report = self.report.with_context(force_print_to_client=True)

        jobs = report.get_print_jobs(report.report_name, self.picking.ids, {})

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["type"], "zpl")
        self.assertEqual(base64.b64decode(jobs[0]["report"]), b"^XA^XZ")

    def test_native_job_fallback_uses_real_stock_delivery_method(self):
        self._disable_oca(self.report)
        native_printer = self.env["printer.printer"].create(
            {
                "name": "Native ZPL printer",
                "type": "zpl",
                "ip_address": "127.0.0.1",
            }
        )
        self.report.printer_ids = [(6, 0, native_printer.ids)]
        self._create_attachment(
            "LabelShipping-sendcloud-1.zpl",
            b"^XA^XZ",
            mimetype="text/plain",
        )
        report_model = self.env["ir.actions.report"]

        jobs = report_model.get_print_jobs(
            self.report.report_name, self.picking.ids, {}
        )

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["type"], "zpl")
        self.assertEqual(base64.b64decode(jobs[0]["report"]), b"^XA^XZ")
        with mock.patch(PRINT_DOCUMENT) as print_document:
            direct_result = self.report.print_document(self.picking.ids)
        self.assertFalse(direct_result)
        print_document.assert_not_called()

    def test_native_render_fallback_still_requires_native_printer(self):
        self._disable_oca(self.report)
        self._create_pdf("LabelShipping-sendcloud-1.pdf", b"%PDF-native")

        with self.assertRaisesRegex(UserError, "Configure a printer"):
            self.env["ir.actions.report"]._render_qweb_pdf(
                self.report.report_name, self.picking.ids
            )

    def test_render_qweb_pdf_validates_all_attachments_before_printing(self):
        self._create_pdf("LabelShipping-sendcloud-1.pdf", b"%PDF-first")
        self._create_attachment(
            "LabelShipping-sendcloud-2.png", b"PNG", mimetype="image/png"
        )

        with (
            mock.patch(PRINT_DOCUMENT) as print_document,
            self.assertRaises(UserError),
        ):
            self.report._render_qweb_pdf(self.report.report_name, self.picking.ids)

        print_document.assert_not_called()

    def test_report_lookup_and_unrelated_render_keep_sudo_for_portal(self):
        portal_user = new_test_user(
            self.env,
            login="shipping-portal",
            groups="base.group_portal",
            company_id=self.company.id,
        )
        report_model = self.env["ir.actions.report"].with_user(portal_user)

        report = report_model._stock_delivery_report(self.report.report_name)

        self.assertTrue(report.env.su)
        self.assertEqual(report.env.uid, portal_user.id)
        with (
            mock.patch(
                BASE_RENDER_QWEB_PDF, return_value=(b"%PDF-unrelated", "pdf")
            ) as base_render,
            mock.patch(PRINT_DOCUMENT) as print_document,
        ):
            content, doc_format = report_model._render_qweb_pdf(
                "stock.report_picking", res_ids=[]
            )

        self.assertEqual(content, b"%PDF-unrelated")
        self.assertEqual(doc_format, "pdf")
        base_render.assert_called_once()
        print_document.assert_not_called()

    def test_print_document_does_not_sudo_cross_company_attachments(self):
        other_company = self.env["res.company"].create(
            {
                "name": "Other Shipping Company",
                "currency_id": self.company.currency_id.id,
            }
        )
        warehouse = self.env["stock.warehouse"].create(
            {
                "name": "Other Shipping Warehouse",
                "code": "OTHER",
                "company_id": other_company.id,
            }
        )
        other_picking = self.env["stock.picking"].create(
            {"picking_type_id": warehouse.out_type_id.id}
        )
        self._create_pdf(
            "LabelShipping-sendcloud-other-company.pdf",
            b"%PDF-other-company",
            picking=other_picking,
        )
        stock_user = new_test_user(
            self.env,
            login="shipping-stock-user",
            groups="base.group_user,stock.group_stock_user",
            company_id=self.company.id,
            company_ids=[(6, 0, [self.company.id])],
        )
        own_attachment = self._create_pdf(
            "LabelShipping-sendcloud-own-company.pdf", b"%PDF-own-company"
        )
        report = self.report.with_user(stock_user)

        with mock.patch(PRINT_DOCUMENT, return_value=True) as print_document:
            own_result = report.print_document(self.picking.ids)
            with self.assertRaisesRegex(UserError, "No shipping documents were found"):
                report.print_document(other_picking.ids)

        self.assertTrue(own_result)
        print_document.assert_called_once()
        self.assertEqual(print_document.call_args.args[1], own_attachment.raw.content)
