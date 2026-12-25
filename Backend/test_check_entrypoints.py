"""Guard the developer test/check launcher; no database or broker is needed."""
import os
import sys
from unittest import TestCase
from unittest.mock import patch, call

import check_all
import manage


class CheckEntrypointTests(TestCase):
    def test_default_settings_are_isolated_only_for_test_command(self):
        for command, expected in (("test", "config.settings.test"), ("runserver", "config.settings.dev"),
                                  ("check", "config.settings.dev")):
            with self.subTest(command=command), patch.dict(os.environ), patch.object(sys, "argv", ["manage.py", command]), \
                    patch("django.core.management.execute_from_command_line") as execute:
                os.environ.pop("DJANGO_SETTINGS_MODULE", None)
                manage.main()
                self.assertEqual(os.environ["DJANGO_SETTINGS_MODULE"], expected)
                execute.assert_called_once_with(["manage.py", command])

    def test_explicit_settings_remain_untouched(self):
        args = ["manage.py", "test", "--settings=other.settings"]
        with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings.dev"}), \
                patch.object(sys, "argv", args), patch("django.core.management.execute_from_command_line") as execute:
            manage.main()
            self.assertEqual(os.environ["DJANGO_SETTINGS_MODULE"], "config.settings.dev")
            execute.assert_called_once_with(args)

    def test_batched_checks_preserve_all_stages_and_test_selection(self):
        with patch.dict(os.environ, {"DJANGO_SETTINGS_MODULE": "config.settings.dev"}), \
                patch.object(sys, "argv", ["check_all.py", "apps.accounts", "-v", "2"]), \
                patch("django.setup") as setup, patch("os.chdir"), patch("django.core.management.call_command") as command:
            check_all.main()
            self.assertEqual(os.environ["DJANGO_SETTINGS_MODULE"], "config.settings.test")
            self.assertEqual(os.environ["FEATURE_AUTOMATED_EXECUTION_ENABLED"], "false")
            self.assertEqual(os.environ["V55_AUTO_SCAN_ENABLED"], "false")
            setup.assert_called_once_with()
            self.assertEqual(command.call_args_list, [
                call("check", verbosity=2),
                call("makemigrations", check_changes=True, dry_run=True, interactive=False,
                     skip_checks=False, verbosity=2),
                call("test", "apps.accounts", interactive=False, verbosity=2),
            ])

    def test_offline_guard_detects_even_swallowed_attempts_and_restores_methods(self):
        import socket
        from offline_test_guard import block_test_network, OfflineNetworkAttempt
        connect = socket.socket.connect
        resolver = socket.getaddrinfo
        reverse_resolver = socket.getnameinfo
        with self.assertRaisesRegex(RuntimeError, "socket.connect.*socket.getaddrinfo.*socket.getnameinfo"):
            with block_test_network():
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    with self.assertRaises(OfflineNetworkAttempt):
                        sock.connect(("127.0.0.1", 9))
                with self.assertRaises(OfflineNetworkAttempt):
                    socket.getaddrinfo("fixture.invalid", 443)
                with self.assertRaises(OfflineNetworkAttempt):
                    socket.getnameinfo(("192.0.2.1", 443), 0)
        self.assertIs(socket.socket.connect, connect)
        self.assertIs(socket.getaddrinfo, resolver)
        self.assertIs(socket.getnameinfo, reverse_resolver)

    def test_offline_guard_allows_no_network_fixture_work(self):
        from offline_test_guard import block_test_network
        with block_test_network():
            import socket
            from django.core.mail.utils import DNS_NAME
            self.assertEqual(DNS_NAME.get_fqdn(), "fixture.invalid")
            left, right = socket.socketpair()
            with left, right:
                left.sendall(b"fixture")
                self.assertEqual(right.recv(7), b"fixture")
