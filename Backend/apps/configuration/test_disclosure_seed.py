from unittest.mock import patch

from django.test import TestCase

from apps.configuration.apps import _seed_defaults
from apps.configuration.models import RiskDisclosure


class DisclosureSeedTests(TestCase):
    def test_new_seed_is_not_labelled_as_official_sebi_text(self):
        with patch.object(RiskDisclosure.objects, "get_or_create") as create:
            _seed_defaults(sender=None)
        create.assert_called_once()
        defaults = create.call_args.kwargs["defaults"]
        self.assertEqual(defaults["title"], "General Market & F&O Risk Disclosure")
        self.assertEqual(create.call_args.kwargs["version"], "1.0")
        self.assertIn("Past performance is not indicative", defaults["content"])

    def test_existing_seed_title_is_not_overwritten(self):
        disclosure = RiskDisclosure.objects.get(organization=None, version="1.0")
        disclosure.title = "Legacy review fixture"
        disclosure.save(update_fields=["title"])
        original_content = disclosure.content
        _seed_defaults(sender=None)
        disclosure.refresh_from_db()
        self.assertEqual(disclosure.title, "Legacy review fixture")
        self.assertEqual(disclosure.content, original_content)
