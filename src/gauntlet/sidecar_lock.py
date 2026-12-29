"""The exclusive lock that check-in and spend records share while they read and extend a sidecar file."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from gauntlet.ledger import Ledger

if sys.platform != "win32":
    import fcntl


@contextmanager
def locked_sidecar(path: str | Path) -> Iterator[Ledger]:
    """Yield the verified sidecar with an exclusive file lock where supported."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as handle:
        if sys.platform != "win32":
            fcntl.flock(handle, fcntl.LOCK_EX)
        data = target.read_bytes()
        complete = data[: data.rfind(b"\n") + 1]
        if len(complete) != len(data):
            with target.open("r+b") as writer:
                writer.truncate(len(complete))
        yield Ledger._reopen(target, complete)
