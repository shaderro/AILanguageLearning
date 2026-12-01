import unittest
from unittest.mock import patch
from pydantic import ValidationError
from backend.api.auth_routes import MagicLinkEmailRequest
from backend.services.magic_link_email import send_magic_login_email


class AnalyzeAuthTest(unittest.TestCase):
    def test_same_email_delivery_new_callback(self):
        with patch('backend.services.magic_link_email.RESEND_API_KEY', 'fixture'), patch(
            'backend.services.magic_link_email.FRONTEND_ORIGIN', 'http://localhost:5173'), patch(
            'backend.services.magic_link_email.resend.Emails.send') as send:
            send_magic_login_email(to_email='fixture@example.invalid', raw_magic_token='fixture-token', destination='analyze-text')
            message = send.call_args.args[0]
            self.assertIn('/analyze-auth.html?token=fixture-token', message['html'])
            self.assertNotIn('/auth/callback', message['html'])

    def test_legacy_callback_remains_compatible(self):
        with patch('backend.services.magic_link_email.RESEND_API_KEY', 'fixture'), patch(
            'backend.services.magic_link_email.resend.Emails.send') as send:
            send_magic_login_email(to_email='fixture@example.invalid', raw_magic_token='fixture-token')
            self.assertIn('/auth/callback?token=', send.call_args.args[0]['html'])

    def test_destination_is_allowlisted(self):
        self.assertIsNone(MagicLinkEmailRequest(email='fixture@example.invalid').destination)
        self.assertEqual(MagicLinkEmailRequest(email='fixture@example.invalid', destination='analyze-text').destination, 'analyze-text')
        with self.assertRaises(ValidationError):
            MagicLinkEmailRequest(email='fixture@example.invalid', destination='https://untrusted.invalid')


if __name__ == '__main__':
    unittest.main()
