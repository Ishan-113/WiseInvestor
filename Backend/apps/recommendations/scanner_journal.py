"""Atomic JSON publication for scanner files, including Windows readers.

Progress is disposable telemetry. Observation journals are mandatory state:
if the latter cannot be replaced atomically, the caller must fail closed.
This does not coordinate multiple writers; existing worker locks remain required.
"""
import json
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time


logger = logging.getLogger(__name__)
# Six retries, 630 ms total backoff. No unbounded waits on sharing violations.
_RETRY_DELAYS = (0.01, 0.02, 0.04, 0.08, 0.16, 0.32)


def _sharing_error(exc):
    return isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32, 33)


def replace_with_retry(source, destination):
    for delay in (*_RETRY_DELAYS, None):
        try:
            os.replace(source, destination)
            return
        except OSError as exc:
            if delay is None or not _sharing_error(exc):
                raise
            time.sleep(delay)


def write_json(path, value, *, best_effort=False, **json_kwargs):
    """Publish complete JSON by replacing its destination, never truncate it.

    Returns True on publication. With best_effort=True, a write or serialization
    failure logs only its exception type and returns False; the previous
    progress file remains intact. Mandatory writes propagate errors: the
    caller must not advance/publish state that was not durably written.
    Mandatory writes flush file contents before replacement; filesystem-level
    crash persistence of the directory entry is platform dependent.
    """
    path = Path(path)
    temporary = None
    try:
        payload = json.dumps(value, **json_kwargs)
        # The temporary file is a unique sibling, on the same filesystem.
        # Close its handle before replacement (necessary for Windows).
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                 prefix=f".{path.name}.", suffix=".tmp",
                                 delete=False) as file:
            temporary = Path(file.name)
            file.write(payload)
            file.flush()
            if not best_effort:
                os.fsync(file.fileno())
        replace_with_retry(temporary, path)
        temporary = None
        return True
    except (OSError, TypeError, ValueError) as exc:
        if not best_effort:
            raise
        logger.warning("Scanner progress write skipped (%s).", type(exc).__name__)
        return False
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError as exc:
                # Never delete another writer's or an older attempt's temp.
                # Preserve the original exception/return even if cleanup fails.
                logger.warning("Scanner journal temporary cleanup failed (%s).",
                               type(exc).__name__)


def owner_gone(pid):
    """Unknown or inaccessible owners retain the lock. Never signal Windows PIDs."""
    if type(pid) is not int or not 0 < pid < 2**31 or pid == os.getpid():
        return False
    if os.name == "nt":
        import _winapi
        try:
            handle = _winapi.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE only
        except OSError as exc:
            return exc.winerror == 87  # ERROR_INVALID_PARAMETER: no such process
        try:
            # A terminated worker can retain its PID while another process holds a handle.
            return _winapi.WaitForSingleObject(handle, 0) == _winapi.WAIT_OBJECT_0
        except OSError:
            return False
        finally:
            _winapi.CloseHandle(handle)
    else:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except OSError:
            pass
    return False
