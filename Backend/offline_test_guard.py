"""Python-socket tripwire for an explicitly offline synthetic test process.

This is not an OS firewall: native extensions/subprocesses can bypass Python
patches. No production import or runtime traffic is modified. Any attempted
Python network operation fails the suite even if app code catches the first
exception. Only operation names and redacted filename/function call sites,
never endpoints or credentials, are reported.
"""
from contextlib import ExitStack, contextmanager
from pathlib import PurePath
from traceback import extract_stack
import socket
from threading import local
from unittest.mock import patch


class OfflineNetworkAttempt(OSError):
    pass


@contextmanager
def block_test_network():
    attempts = {}
    pairing = local()
    original_pair = socket.socketpair
    original_connect = socket.socket.connect

    def make_pair(*args, **kwargs):
        # Windows stdlib socketpair creates its OWN ephemeral loopback pair.
        # Allow only that synchronous call in its own thread, never general localhost.
        previous = getattr(pairing, "active", False)
        pairing.active = True
        try:
            return original_pair(*args, **kwargs)
        finally:
            pairing.active = previous

    def connect(sock, address):
        if getattr(pairing, "active", False) and isinstance(address, tuple) and address[0] in ("127.0.0.1", "::1"):
            return original_connect(sock, address)
        return deny("socket.connect")(sock, address)

    def deny(operation):
        def blocked(*args, **kwargs):
            if operation not in attempts:
                # Function names and filenames only; no arguments, source lines or endpoints.
                attempts[operation] = " > ".join(PurePath(frame.filename).name + ":" + frame.name for frame in extract_stack(limit=7)[:-1])
            raise OfflineNetworkAttempt("Network API denied in offline synthetic tests: " + operation)
        return blocked

    try:
        with ExitStack() as stack:
            # No allowed loopback TCP/UDP: a developer broker proxy, Redis or
            # local real app could otherwise be reachable. socketpair remains
            # available for the event loop and does not target an endpoint.
            stack.enter_context(patch.object(socket, "socketpair", make_pair))
            stack.enter_context(patch.object(socket.socket, "connect", connect))
            for method in ("connect_ex", "sendto", "sendmsg"):
                if hasattr(socket.socket, method):
                    stack.enter_context(patch.object(socket.socket, method, deny("socket." + method)))
            for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex", "gethostbyaddr", "getnameinfo"):
                stack.enter_context(patch.object(socket, name, deny("socket." + name)))
            # Generating MIME Message-IDs uses Django's lazy machine FQDN.
            # Fixture mail does not need real DNS; use a reserved synthetic name.
            from django.core.mail.utils import DNS_NAME
            stack.enter_context(patch.object(DNS_NAME, "_fqdn", "fixture.invalid", create=True))
            yield
    finally:
        if attempts:
            raise RuntimeError("Offline fixture run attempted Python networking: " + ", ".join(sorted(attempts)) + " | calls: " + "; ".join(f"{op}: {chain}" for op, chain in sorted(attempts.items())))
