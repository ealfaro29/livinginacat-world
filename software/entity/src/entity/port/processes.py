"""Application process operations; callers own runtime policy and shutdown budgets."""

import subprocess
import uuid
from pathlib import Path

from entity.port._select import native as _native


def spawn_managed(argv: list[str]) -> subprocess.Popen:
    """Isolate terminal signals; the caller requests graceful shutdown via stdin EOF."""
    return subprocess.Popen(
        argv, stdin=subprocess.PIPE, **_native.process_group_options()
    )


def termination_signals() -> tuple[int, ...]:
    """Signals replayed after graceful server shutdown besides Ctrl+C."""
    return _native.termination_signals()


def prepare_managed_runtime() -> None:
    """Perform native initialization before a managed control reader starts."""
    _native.prepare_managed_runtime()


def pid_alive(pid: int) -> bool:
    return _native.pid_alive(pid)


def linux_boot_id() -> str:
    """Stable identifier for this Linux boot, or empty when unavailable."""
    try:
        text = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii")
        return str(uuid.UUID(text.strip()))
    except (ValueError, OSError):
        return ""


def predates_linux_boot(timestamp: int | float) -> bool:
    """Check the Linux boot epoch for records written before boot IDs were stored."""
    try:
        with Path("/proc/stat").open(encoding="ascii") as stats:
            for line in stats:
                if line.startswith("btime "):
                    return timestamp < int(line.removeprefix("btime "))
    except (ValueError, OSError):
        pass
    return False


def remote_shutdown_supported() -> bool:
    return _native.REMOTE_SHUTDOWN_SUPPORTED


def request_shutdown(pid: int) -> None:
    _native.request_shutdown(pid)
