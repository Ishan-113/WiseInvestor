import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.test import SimpleTestCase

from .hybrid_v55 import features

BACKEND = Path(__file__).resolve().parents[2]
LEAKER = "apps.recommendations.test_hybrid_owner_preview"


class CacheIsolationTests(SimpleTestCase):
    def test_cache_root_is_outside_protected_roots_even_with_env_cleared(self):
        for env in (dict(os.environ), {k: v for k, v in os.environ.items() if k != "LOCALAPPDATA"}):
            with patch.dict(os.environ, env, clear=True):
                root = os.path.normcase(os.path.realpath(features.cache_root()))
                for protected in settings.PROTECTED_CACHE_ROOTS:
                    self.assertFalse(root.startswith(protected + os.sep), root)

    def test_guard_blocks_write_replace_delete_and_cleanup(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        real = base / "WiseInvestor"
        real.mkdir()
        sentinel = real / "strict_eligible_2026-12-30.json"
        sentinel.write_text("REAL")
        outside = base / "other.tmp"
        outside.write_text("x")
        protected = os.path.normcase(os.path.realpath(real))
        settings.PROTECTED_CACHE_ROOTS.append(protected)
        try:
            for action in (lambda: sentinel.write_text("bad"), lambda: os.replace(outside, sentinel),
                           lambda: sentinel.unlink(), lambda: shutil.rmtree(real),
                           lambda: (real / "new").mkdir()):
                with self.assertRaises(PermissionError):
                    action()
            self.assertEqual(sentinel.read_text(), "REAL")
        finally:
            settings.PROTECTED_CACHE_ROOTS.remove(protected)

    def test_previously_leaking_module_leaves_a_real_manifest_untouched(self):
        with tempfile.TemporaryDirectory() as fake:
            cache = Path(fake) / "WiseInvestor" / "HybridCache"
            cache.mkdir(parents=True)
            manifest = cache / "strict_eligible_2026-12-30.json"
            manifest.write_text('{"sentinel": true}')
            before = hashlib.sha256(manifest.read_bytes()).hexdigest()
            env = dict(os.environ, LOCALAPPDATA=fake, HOME=fake, USERPROFILE=fake)
            done = subprocess.run([sys.executable, "manage.py", "test", LEAKER, "--settings=config.settings.test"],
                                  cwd=BACKEND, env=env, capture_output=True, text=True, timeout=300)
            self.assertEqual(done.returncode, 0, done.stderr[-2000:])
            self.assertEqual(hashlib.sha256(manifest.read_bytes()).hexdigest(), before)
            self.assertEqual([p.name for p in cache.iterdir()], [manifest.name])
