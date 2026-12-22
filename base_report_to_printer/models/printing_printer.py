# Copyright (c) 2007 Ferran Pegueroles <ferran@pegueroles.com>
# Copyright (c) 2009 Albert Cervera i Areny <albert@nan-tic.com>
# Copyright (C) 2011 Agile Business Group sagl (<http://www.agilebg.com>)
# Copyright (C) 2011 Domsense srl (<http://www.domsense.com>)
# Copyright (C) 2013-2014 Camptocamp (<http://www.camptocamp.com>)
# Copyright (C) 2016 SYLEAM (<http://www.syleam.fr>)
# Copyright (C) 2023 Jacques-Etienne Baudoux (BCIM) <je@bcim.be>
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import errno
import logging
import os
from tempfile import mkstemp

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

try:
    import cups
except ImportError:
    _logger.debug("Cannot `import cups`.")


class PrintingPrinter(models.Model):
    """
    Printers
    """

    _name = "printing.printer"
    _description = "Printer"
    _order = "name"

    name = fields.Char(required=True, index=True)
    active = fields.Boolean(default=True)
    server_id = fields.Many2one(
        comodel_name="printing.server",
        string="Server",
        help="Server used to access this printer.",
    )
    job_ids = fields.One2many(
        comodel_name="printing.job",
        inverse_name="printer_id",
        string="Jobs",
        help="Jobs printed on this printer.",
    )
    system_name = fields.Char(required=True, index=True)
    backend = fields.Selection(
        selection=[("cups", "Cups")],
        required=True,
        default="cups",
    )
    default = fields.Boolean(readonly=True)
    status = fields.Selection(
        selection=[
            ("unavailable", "Unavailable"),
            ("printing", "Printing"),
            ("unknown", "Unknown"),
            ("available", "Available"),
            ("error", "Error"),
            ("server-error", "Server Error"),
        ],
        required=True,
        readonly=True,
        default="unknown",
    )
    status_message = fields.Char(readonly=True)
    model = fields.Char(readonly=True)
    location = fields.Char(readonly=True)
    uri = fields.Char(string="URI", readonly=True)
    input_tray_ids = fields.One2many(
        comodel_name="printing.tray.input",
        inverse_name="printer_id",
        string="Paper Sources",
    )
    output_tray_ids = fields.One2many(
        comodel_name="printing.tray.output",
        inverse_name="printer_id",
        string="Output trays",
    )
    multi_thread = fields.Boolean(
        compute="_compute_multi_thread", readonly=False, store=True
    )

    @api.constrains("server_id", "backend")
    def _check_server_id(self):
        for printer in self:
            if printer.backend == "cups" and not printer.server_id:
                raise ValidationError(
                    _("Server is required for printers using the Cups backend.")
                )

    @api.depends("server_id.multi_thread")
    def _compute_multi_thread(self):
        for printer in self:
            printer.multi_thread = printer.server_id.multi_thread

    def _prepare_update_from_cups(self, cups_connection, cups_printer):
        mapping = {3: "available", 4: "printing", 5: "error"}
        cups_vals = {
            "name": self.name or cups_printer["printer-info"],
            "model": cups_printer.get("printer-make-and-model", False),
            "location": cups_printer.get("printer-location", False),
            "uri": cups_printer.get("device-uri", False),
            "status": mapping.get(cups_printer.get("printer-state"), "unknown"),
            "status_message": cups_printer.get("printer-state-message", ""),
        }

        # prevent write if the field didn't change
        vals = {
            fieldname: value
            for fieldname, value in cups_vals.items()
            if not self or value != self[fieldname]
        }

        printer_uri = cups_printer["printer-uri-supported"]
        printer_system_name = printer_uri[printer_uri.rfind("/") + 1 :]
        ppd_info = cups_connection.getPPD3(printer_system_name)
        ppd_path = ppd_info[2]
        if not ppd_path:
            return vals

        ppd = cups.PPD(ppd_path)
        input_options = ppd.findOption("InputSlot")
        output_options = ppd.findOption("OutputBin")
        try:
            os.unlink(ppd_path)
        except OSError as err:
            # ENOENT means No such file or directory
            # The file has already been deleted, we can continue the update
            if err.errno != errno.ENOENT:
                raise
        if input_options:
            vals["input_tray_ids"] = [
                (0, 0, {"name": opt["text"], "system_name": opt["choice"]})
                for opt in input_options.choices
                if opt["choice"] not in self.input_tray_ids.mapped("system_name")
            ]
            trays = [opt["choice"] for opt in input_options.choices]
            vals["input_tray_ids"].extend(
                [
                    (2, tray.id)
                    for tray in self.input_tray_ids
                    if tray.system_name not in trays
                ]
            )

        if output_options:
            vals["output_tray_ids"] = [
                (0, 0, {"name": opt["text"], "system_name": opt["choice"]})
                for opt in output_options.choices
                if opt["choice"] not in self.output_tray_ids.mapped("system_name")
            ]
            trays = [opt["choice"] for opt in output_options.choices]
            vals["output_tray_ids"].extend(
                [
                    (2, tray.id)
                    for tray in self.output_tray_ids
                    if tray.system_name not in trays
                ]
            )
        return vals

    def print_document(self, report, content, **print_opts):
        """Print a file
        Format could be pdf, qweb-pdf, raw, ...
        """
        self.ensure_one()
        fd, file_name = mkstemp()
        if isinstance(content, str):
            content = content.encode()
        try:
            os.write(fd, content)
        finally:
            os.close(fd)

        return self.print_file(file_name, report=report, **print_opts)

    @staticmethod
    def _set_option_doc_format(report, value):
        return {"raw": "True"} if value == "raw" else {}

    # Backwards compatibility of builtin used as kwarg
    _set_option_format = _set_option_doc_format

    def _set_option_input_tray(self, report, value):
        """Note we use self here as some older PPD use tray
        rather than InputSlot so we may need to query printer in override"""
        return {"InputSlot": str(value)} if value else {}

    def _set_option_output_tray(self, report, value):
        return {"OutputBin": str(value)} if value else {}

    @staticmethod
    def _set_option_noop(report, value):
        return {}

    _set_option_action = _set_option_noop
    _set_option_printer = _set_option_noop

    def print_options(self, report=None, **print_opts):
        options = {}
        for option, value in print_opts.items():
            try:
                options.update(getattr(self, "_set_option_%s" % option)(report, value))
            except AttributeError:
                options[option] = str(value)
        return options

    def print_file(self, file_name, report=None, **print_opts):
        """Print a file"""
        self.ensure_one()
        title = print_opts.pop("title", file_name)
        connection = self.server_id._open_connection(raise_on_error=True)
        options = self.print_options(report=report, **print_opts)

        _logger.debug(
            f"Sending job to CUPS printer {self.system_name} on "
            f"{self.server_id.address} with options {options}"
        )
        connection.printFile(self.system_name, file_name, title, options=options)
        _logger.info(f"Printing job: '{file_name}' on {self.server_id.address}")
        try:
            os.remove(file_name)
        except OSError as exc:
            _logger.warning(f"Unable to remove temporary file {file_name}: {exc}")
        return True

    def set_default(self):
        if not self:
            return
        self.ensure_one()
        default_printers = self.search([("default", "=", True)])
        default_printers.unset_default()
        self.write({"default": True})
        return True

    def unset_default(self):
        self.write({"default": False})
        return True

    def get_default(self):
        return self.search([("default", "=", True)], limit=1)

    def action_cancel_all_jobs(self):
        self.ensure_one()
        return self.cancel_all_jobs()

    def cancel_all_jobs(self, purge_jobs=False):
        for printer in self:
            connection = printer.server_id._open_connection()
            try:
                connection.cancelAllJobs(
                    name=printer.system_name, purge_jobs=purge_jobs
                )
            except (cups.IPPError, cups.HTTPError, OSError) as error:
                # CUPS drops the connection when the printer is offline or
                # unreachable (e.g. "Bad file descriptor" / "Service
                # Unavailable" after a socket timeout). Show a readable
                # message instead of the raw traceback.
                _logger.warning(
                    "Cannot cancel jobs of printer %s: %s", printer.name, error
                )
                raise UserError(
                    _(
                        "Failed to cancel the jobs of printer %(printer)s.\n\n"
                        "CUPS returned: %(error)s\n\n"
                        "Check that the printer is online and reachable from "
                        "the CUPS server.",
                        printer=printer.name,
                        error=error,
                    )
                ) from error

        # Job/printer states are refreshed asynchronously by the
        # "Update Printers Jobs" scheduled action (runs every minute).
        # Updating them synchronously here would call update_jobs(), which in
        # turn calls update_printers() and getPPD3() for every printer. On slow
        # or network printers getPPD3() can take 10-20s each, blocking the HTTP
        # request for minutes and leaving the web client stuck on "Loading"
        # until the worker times out.
        return True

    def enable(self):
        for printer in self:
            connection = printer.server_id._open_connection()
            connection.enablePrinter(printer.system_name)

        # Update printers' stats into Odoo
        self.mapped("server_id").update_printers()

        return True

    def disable(self):
        for printer in self:
            connection = printer.server_id._open_connection()
            connection.disablePrinter(printer.system_name)

        # Update printers' stats into Odoo
        self.mapped("server_id").update_printers()

        return True

    def print_test_page(self):
        for printer in self:
            connection = printer.server_id._open_connection()
            try:
                if printer.model == "Local Raw Printer":
                    fd, file_name = mkstemp()
                    try:
                        os.write(fd, b"TEST")
                    finally:
                        os.close(fd)
                    connection.printTestPage(printer.system_name, file=file_name)
                else:
                    connection.printTestPage(printer.system_name)
            except (cups.IPPError, cups.HTTPError, OSError) as error:
                _logger.warning(
                    "Cannot print a test page on printer %s: %s",
                    printer.name,
                    error,
                )
                raise UserError(
                    _(
                        "Failed to print a test page on printer %(printer)s.\n\n"
                        "CUPS returned: %(error)s\n\n"
                        "Check that the printer is online and reachable from "
                        "the CUPS server.",
                        printer=printer.name,
                        error=error,
                    )
                ) from error

        # See cancel_all_jobs(): job states are refreshed asynchronously by the
        # "Update Printers Jobs" scheduled action to avoid blocking the request.

        return True
