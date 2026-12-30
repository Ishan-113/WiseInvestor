import typing
from pathlib import Path

from django.test import SimpleTestCase

from .v55 import paper


class PaperImportTests(SimpleTestCase):
    def test_annotations_resolve(self):
        # Fails without the import on every version, including 3.14 where
        # annotations are deferred and a plain import would succeed.
        hints = typing.get_type_hints(paper._atomic_replace)
        self.assertIs(hints["tmp"], Path)
        self.assertIs(hints["target"], Path)
