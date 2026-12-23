from django.test import SimpleTestCase
from django.template import Context, Template
from apps.organizations.templatetags.privacy_mask import mask_email, mask_ip, mask_phone


class PrivacyMaskTests(SimpleTestCase):
    def test_mask_values(self):
        self.assertEqual(mask_email("member@example.test"), "m***@e***.test")
        self.assertEqual(mask_ip("192.0.2.10"), "192.***.***.10")
        self.assertEqual(mask_ip("2001:db8::1"), "2001:****:****:****:****:****:****:0001")
        self.assertEqual(mask_phone("+91 98765 43210"), "****3210")
        self.assertEqual(mask_email(None), "-")
        self.assertEqual(mask_ip("not-an-ip"), "****")

    def test_raw_values_are_not_written_into_rendered_html(self):
        template = Template("{% load privacy_mask %}<span title=\"{{ email|mask_email }}\">{{ email|mask_identity }}</span> {{ ip|mask_ip }} {{ phone|mask_phone }}")
        html = template.render(Context({"email":"member@example.test","ip":"192.0.2.10","phone":"+919876543210"}))
        for raw in ("member@example.test", "192.0.2.10", "+919876543210"):
            self.assertNotIn(raw, html)
        self.assertIn("m***@e***.test", html)
