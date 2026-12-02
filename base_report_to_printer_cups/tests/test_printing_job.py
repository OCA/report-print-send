# Copyright 2016 LasLabs Inc.
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import logging
from unittest import mock

from odoo import exceptions, fields

from .common import ReportToPrinterCupsCommon

model = "odoo.addons.base_report_to_printer_cups.models.printing_server"


class TestPrintingJob(ReportToPrinterCupsCommon):
    def setUp(self):
        super().setUp()
        self.Model = self.env["printing.server"]
        self.server = self.Model.create({})
        self.printer_vals = {
            "name": "Printer",
            "backend": "cups",
            "server_id": self.server.id,
            "system_name": "Sys Name",
            "default": True,
            "status": "unknown",
            "status_message": "Msg",
            "model": "res.users",
            "location": "Location",
            "uri": "URI",
        }
        self.job_vals = {
            "server_id": self.server.id,
            "job_id_cups": 1,
            "job_media_progress": 0,
            "time_at_creation": fields.Datetime.now(),
        }

    def new_printer(self):
        return self.env["printing.printer"].create(self.printer_vals)

    def new_job(self, printer, vals=None):
        values = self.job_vals
        if vals is not None:
            values.update(vals)
        values["printer_id"] = printer.id
        return self.env["printing.job"].create(values)

    def test_01_cancel_job_error(self):
        """It should catch any exception from CUPS and update status"""
        with (
            mock.patch(f"{model}.cups") as cups,
            self.assertLogs(level=logging.WARNING) as logs,
        ):
            cups.Connection.side_effect = Exception
            printer = self.new_printer()
            job = self.new_job(printer, {"job_id_cups": 2})
            job.action_cancel()
            cups.Connection.side_effect = None
            self.assertEqual(cups.Connection().cancelJob.call_count, 0)

            self.assertEqual(len(logs.records), 3)
            self.assertEqual(logs.records[0].levelno, logging.WARNING)

    def test_03_job_on_non_cups_printer_does_not_require_cups_fields(self):
        """Jobs on printers without a CUPS server need no CUPS-specific fields."""
        printer_vals = {
            key: value
            for key, value in self.printer_vals.items()
            if key not in ("backend", "server_id")
        }
        printer = self.env["printing.printer"].create(printer_vals)
        job = self.env["printing.job"].create(
            {
                "printer_id": printer.id,
                "time_at_creation": fields.Datetime.now(),
            }
        )
        self.assertFalse(job.server_id)
        self.assertFalse(job.job_id_cups)

    def test_04_cups_job_requires_job_id_cups(self):
        """Jobs on a CUPS-managed printer must have a CUPS job id."""
        printer = self.new_printer()
        with self.assertRaises(exceptions.ValidationError):
            self.env["printing.job"].create(
                {
                    "printer_id": printer.id,
                    "time_at_creation": fields.Datetime.now(),
                }
            )

    @mock.patch(f"{model}.cups")
    def test_02_cancel_job(self, cups):
        """It should catch any exception from CUPS and update status"""
        printer = self.new_printer()
        job = self.new_job(printer)
        job.cancel()
        cups.Connection().cancelJob.assert_any_call(job.job_id_cups, purge_job=False)
