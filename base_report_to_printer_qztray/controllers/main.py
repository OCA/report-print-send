# Copyright (C) 2022 PESOL (<http://www.camptocamp.com>)
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import base64
import re

from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from werkzeug.exceptions import BadRequest, Forbidden

from odoo import http
from odoo.http import request

# qz-tray.js never sends the call itself to be signed, but the hexadecimal
# SHA-256 digest of its JSON representation.
QZ_DIGEST_RE = re.compile(r"[0-9a-f]{64}")


class SignMessage(http.Controller):
    def _check_qz_access(self):
        """Portal users also satisfy ``auth="user"``, so check the group too."""
        if not request.env.user.has_group("base_report_to_printer.printing_group_user"):
            raise Forbidden()

    @http.route("/qz-certificate/", auth="user")
    def qz_certificate(self, **kwargs):
        self._check_qz_access()
        config_param_sudo = request.env["ir.config_parameter"].sudo()
        cert = config_param_sudo.get_param("qz.certificate", default=False)
        return request.make_response(cert, [("Content-Type", "text/plain")])

    @http.route("/qz-sign-message/", auth="user")
    def qz_sign_message(self, **kwargs):
        self._check_qz_access()
        message = kwargs.get("request", "")
        if not QZ_DIGEST_RE.fullmatch(message):
            raise BadRequest()
        config_param_sudo = request.env["ir.config_parameter"].sudo()
        key_pem = config_param_sudo.get_param("qz.key", default=False)
        private_key = serialization.load_pem_private_key(
            key_pem.encode("utf-8"), password=None, backend=default_backend()
        )
        signature = private_key.sign(
            message.encode("utf-8"), padding.PKCS1v15(), hashes.SHA512()
        )
        data_base64 = base64.b64encode(signature)
        return request.make_response(data_base64, [("Content-Type", "text/plain")])
