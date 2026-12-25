"""An outside referee: a separate process that holds the held-out items and releases them once.

The researcher's machine never holds the held-out items. ``serve_referee`` runs on a machine the
researchers cannot read, keeps the items, and writes each release to its own hash-chained record.
``Referee(url)`` stands in for the held-out ``Split`` in a study: it knows the split's name, size, and
fingerprint, so the spec hash pins the held-out items without holding them, and it fetches them only
when the confirm rung opens the held-out split. The referee releases the items to one spec, once; a second
spec asking for them is refused, whatever the researchers' own ledgers say.

    serve_referee(HELD_OUT, name="held-out", record="referee.jsonl", port=8765)   # on the referee's machine
    splits = Splits(dev=Split("dev", DEV), held_out=Referee("http://referee:8765"))  # in the study

The referee holds data and counts looks. It does not run the evaluator, so it cannot see how the
researchers score the items it releases.
"""

from __future__ import annotations

import threading
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from gauntlet.entities import Split
from gauntlet.preflight.core import key_hash

if TYPE_CHECKING:
    from http.server import ThreadingHTTPServer

__all__ = ["Referee", "RefereeError", "key_hash", "serve_referee"]


class RefereeError(RuntimeError):
    """Raised when the referee cannot be reached, or with ``refused`` set, when it refuses a release."""

    def __init__(self, message: str, *, refused: bool = False) -> None:
        """Keep the message and whether the referee refused, rather than could not be reached."""
        super().__init__(message)
        self.refused = refused


def serve_referee(
    items: Sequence[Any],
    *,
    name: str = "held-out",
    record: str | Path,
    cluster_key: str | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
) -> ThreadingHTTPServer:
    """Serve held-out items to one spec, once, and record every release; returns the running server.

    ``GET /meta`` returns the split's name, size, fingerprint, and key and item hashes. ``POST /release`` with
    ``{"token": <spec hash>}`` returns the items the first time and to the same token again, and refuses
    any other token. The server runs in a daemon thread; call ``shutdown()`` to stop it.
    """
    from gauntlet.referee_http import Desk, Server

    server = Server((host, port), Desk(Split(name, tuple(items), cluster_key), record))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _call(url: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Call the referee through the HTTP client, which loads ``urllib`` only when a referee is used."""
    from gauntlet.referee_http import call

    return call(url, data)


class Referee:
    """The held-out split, kept by an outside referee; use it in place of a held-out ``Split``."""

    def __init__(self, url: str) -> None:
        """Ask the referee what it holds; the items stay sealed until the confirm rung releases them."""
        self.url = url.rstrip("/")
        meta = _call(f"{self.url}/meta")
        self.name: str = meta["name"]
        self.size: int = int(meta["size"])
        self.cluster_key: str | None = meta["cluster_key"]
        self.fingerprint: str = meta["fingerprint"]
        self.digest: str = meta["digest"]
        self.key_hashes: frozenset[str] = frozenset(meta["key_hashes"])
        self.item_hashes: list[str] | None = meta.get("item_hashes")
        self._items: tuple[Any, ...] | None = None

    def __repr__(self) -> str:
        """Name the referee, not its items."""
        return f"Referee({self.url!r}, {self.size} items)"

    def release(self, token: str) -> None:
        """Fetch the items for the spec with this hash, and check them against the fingerprint."""
        items = tuple(_call(f"{self.url}/release", {"token": token})["items"])
        if Split(self.name, items, self.cluster_key).fingerprint != self.fingerprint:
            raise RefereeError("the referee released items that do not match the fingerprint it declared", refused=True)
        self._items = items

    @property
    def items(self) -> tuple[Any, ...]:
        """Return the released items; before the confirm rung opens them, refuse."""
        if self._items is None:
            raise RefereeError("the held-out items are with the referee until the confirm rung opens them")
        return self._items
