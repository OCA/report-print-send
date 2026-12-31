# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl).

import base64
import hashlib

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged("post_install", "-at_install")
class TestQzTrayControllers(HttpCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        key_pem = cls.private_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        cls.certificate = "dummy certificate"
        icp = cls.env["ir.config_parameter"].sudo()
        icp.set_param("qz.key", key_pem)
        icp.set_param("qz.certificate", cls.certificate)
        new_test_user(cls.env, login="qz_internal", groups="base.group_user")
        new_test_user(cls.env, login="qz_portal", groups="base.group_portal")
        # Same kind of value as the one sent by qz-tray.js
        cls.digest = hashlib.sha256(
            b'{"call":"printers.find","params":{},"timestamp":1}'
        ).hexdigest()
        cls.sign_url = f"/qz-sign-message?request={cls.digest}"

    def _assert_login_required(self, url):
        response = self.url_open(url, allow_redirects=False)
        self.assertIn(response.status_code, (302, 303))
        self.assertIn("/web/login", response.headers["Location"])

    def test_anonymous(self):
        self._assert_login_required("/qz-certificate")
        self._assert_login_required(self.sign_url)

    @mute_logger("odoo.http")
    def test_portal_user(self):
        self.authenticate("qz_portal", "qz_portal")
        self.assertEqual(self.url_open("/qz-certificate").status_code, 403)
        self.assertEqual(self.url_open(self.sign_url).status_code, 403)

    def test_internal_user(self):
        self.authenticate("qz_internal", "qz_internal")
        response = self.url_open("/qz-certificate")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text, self.certificate)
        response = self.url_open(self.sign_url)
        self.assertEqual(response.status_code, 200)
        # Raises InvalidSignature if it does not match
        self.private_key.public_key().verify(
            base64.b64decode(response.content),
            self.digest.encode(),
            padding.PKCS1v15(),
            hashes.SHA512(),
        )

    @mute_logger("odoo.http")
    def test_not_a_digest(self):
        self.authenticate("qz_internal", "qz_internal")
        for message in ("", "arbitrary", self.digest[:-1], self.digest + "%0A"):
            with self.subTest(message=message):
                response = self.url_open(f"/qz-sign-message?request={message}")
                self.assertEqual(response.status_code, 400)
