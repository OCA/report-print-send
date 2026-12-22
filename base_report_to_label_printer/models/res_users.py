# Copyright (C) 2022 Raumschmiede GmbH - Christopher Hansen (<https://www.raumschmiede.de>)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

from odoo import fields, models


class ResUsers(models.Model):
    _inherit = "res.users"

    default_label_printer_id = fields.Many2one(
        comodel_name="printing.printer", string="Default Label Printer"
    )

    @property
    def SELF_READABLE_FIELDS(self):
        """Allow users to read their own default label printer.

        res.users decides whether a user may read their own record by checking
        SELF_READABLE_FIELDS; any missing field makes the whole read fail the
        "self sudo" fast path and triggers field-level groups checks on the
        rest of the record (e.g. hr private fields).
        """
        return super().SELF_READABLE_FIELDS + ["default_label_printer_id"]

    @property
    def SELF_WRITEABLE_FIELDS(self):
        """Allow users to change their own default label printer."""
        return super().SELF_WRITEABLE_FIELDS + ["default_label_printer_id"]
