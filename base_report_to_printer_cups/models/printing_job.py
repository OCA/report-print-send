# Copyright (C) 2016 SYLEAM (<http://www.syleam.fr>)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import logging

from odoo import api, exceptions, fields, models

_logger = logging.getLogger(__name__)


class PrintingJob(models.Model):
    _inherit = "printing.job"
    _order = "job_id_cups DESC"

    active = fields.Boolean(
        default=True, help="Unchecked if the job is purged from CUPS."
    )
    # Not required at field level: field-level required applies to every
    # printing.job record, which breaks the parent module and other printing
    # backends (qztray, websocket...) that create jobs without CUPS data.
    # It is enforced conditionally by _check_job_id_cups below.
    job_id_cups = fields.Integer(string="Job ID", help="CUPS id for this job.")
    server_id = fields.Many2one(
        comodel_name="printing.server",
        string="Server",
        related="printer_id.server_id",
        store=True,
        help="Server which hosts this job.",
    )
    job_media_progress = fields.Integer(
        string="Media Progress",
        default=0,
        help="Percentage of progress for this job.",
    )

    job_state = fields.Selection(
        selection_add=[
            ("pending held", "Pending Held"),
            ("processing", "Processing"),
            ("processing stopped", "Processing Stopped"),
            ("canceled", "Canceled"),
            ("aborted", "Aborted"),
        ],
    )
    job_state_reason = fields.Selection(
        selection=[
            ("none", "No reason"),
            ("aborted-by-system", "Aborted by the system"),
            ("compression-error", "Error in the compressed data"),
            ("cups-filter-crashed", "CUPS filter crashed"),
            ("document-access-error", "The URI cannot be accessed"),
            ("document-format-error", "Error in the document"),
            ("job-canceled-at-device", "Cancelled at the device"),
            ("job-canceled-by-operator", "Cancelled by the printer operator"),
            ("job-canceled-by-user", "Cancelled by the user"),
            ("job-completed-successfully", "Completed successfully"),
            ("job-completed-with-errors", "Completed with some errors"),
            ("job-completed-with-warnings", "Completed with some warnings"),
            ("job-data-insufficient", "No data has been received"),
            ("job-hold-until-specified", "Currently held"),
            ("job-incoming", "Files are currently being received"),
            ("job-interpreting", "Currently being interpreted"),
            ("job-outgoing", "Currently being sent to the printer"),
            ("job-printing", "Currently printing"),
            ("job-queued", "Queued for printing"),
            ("job-queued-for-marker", "Printer needs ink/marker/toner"),
            ("job-restartable", "Can be restarted"),
            ("job-transforming", "Being transformed into a different format"),
            ("printer-stopped", "Printer is stopped"),
            ("printer-stopped-partly", "Printer state reason set to 'stopped-partly'"),
            (
                "processing-to-stop-point",
                "Cancelled, but printing already processed pages",
            ),
            ("queued-in-device", "Queued at the output device"),
            ("resources-are-not-ready", "Resources not available to print the job"),
            ("service-off-line", "Held because the printer is offline"),
            ("submission-interrupted", "Files were not received in full"),
            ("unsupported-compression", "Compressed using an unknown algorithm"),
            ("unsupported-document-format", "Unsupported format"),
        ],
        string="State Reason",
        help="Reason for the current job state.",
    )

    _job_id_cups_unique = models.Constraint(
        "UNIQUE(job_id_cups, server_id)",
        "The id of the job must be unique per server !",
    )

    @api.constrains("job_id_cups", "printer_id", "server_id")
    def _check_job_id_cups(self):
        """Require the CUPS job id only for jobs on a CUPS-managed printer.

        Jobs created by other printing backends (which have no server) are
        not concerned by CUPS-specific fields.
        """
        for job in self:
            if job.server_id and not job.job_id_cups:
                raise exceptions.ValidationError(
                    self.env._(
                        "The CUPS job ID is required for jobs printed on a "
                        "printer managed by a CUPS server."
                    )
                )

    def cancel(self, purge_job=False):
        res = super().cancel()
        for job in self:
            connection = job.server_id._open_connection()
            if not connection:
                continue
            connection.cancelJob(job.job_id_cups, purge_job=purge_job)
        # Update jobs' states info Odoo
        self.mapped("server_id").update_jobs(which="all", first_job_id=job.job_id_cups)
        return res
