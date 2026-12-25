"""The referee's HTTP server and client, kept apart so ``import gauntlet`` does not load ``http`` and ``urllib``.

``gauntlet.referee`` imports this module only when a referee is served or called.
"""

from __future__ import annotations

import http.client
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast

from gauntlet.entities import Split
from gauntlet.ledger import Ledger
from gauntlet.preflight.core import held_out_content_digest, item_hashes, key_hash, split_keys
from gauntlet.referee import RefereeError


def _meta(split: Split) -> dict[str, Any]:
    """Return what the referee tells anyone about its split: no items, only their counts and hashes."""
    return {
        "name": split.name,
        "size": len(split.items),
        "cluster_key": split.cluster_key,
        "fingerprint": split.fingerprint,
        "digest": held_out_content_digest(split),
        "key_hashes": sorted({key_hash(key) for key in split_keys(split)}),
        "item_hashes": item_hashes(split),
    }


class Desk:
    """The referee's held-out split, what it declares about it, and its record of releases."""

    def __init__(self, split: Split, record: str | Path) -> None:
        """Keep the split and open the record."""
        self.split = split
        self.meta = _meta(split)
        self.ledger = Ledger.open(record)
        self.lock = threading.Lock()

    def release(self, token: str) -> tuple[int, dict[str, Any]]:
        """Release the items to the first spec that asks and to it again; refuse and record any other spec."""
        if not token:
            return 400, {"error": "a release needs the spec hash as its token"}
        with self.lock:
            released = [entry["payload"]["token"] for entry in self.ledger.events("release")]
            if released and released[0] != token:
                self.ledger.append("refused", {"token": token})
                return 409, {"error": f"these held-out items were released to spec {released[0][:12]}"}
            if not released:
                self.ledger.append("release", {"token": token, "fingerprint": self.meta["fingerprint"]})
        return 200, {"items": list(self.split.items)}


class _Handler(BaseHTTPRequestHandler):
    """Answer ``GET /meta`` and ``POST /release`` for the desk the server holds."""

    @property
    def desk(self) -> Desk:
        """Return the desk of the server this request came to."""
        return cast(Server, self.server).desk

    def _send(self, status: int, body: dict[str, Any]) -> None:
        """Write one JSON answer."""
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        """Return what the referee declares about its split."""
        self._send(*((200, self.desk.meta) if self.path == "/meta" else (404, {"error": "unknown path"})))

    def do_POST(self) -> None:
        """Release the items to the spec named by the token, or refuse."""
        if self.path != "/release":
            self._send(404, {"error": "unknown path"})
            return
        length = int(self.headers.get("Content-Length", "0"))
        self._send(*self.desk.release(str(json.loads(self.rfile.read(length) or b"{}").get("token", ""))))

    def log_message(self, format: str, *args: Any) -> None:
        """Stay quiet: the record holds every release and refusal."""
        del format, args


class Server(ThreadingHTTPServer):
    """An HTTP server that holds one referee desk."""

    def __init__(self, address: tuple[str, int], desk: Desk) -> None:
        """Bind the server and keep the desk."""
        super().__init__(address, _Handler)
        self.desk = desk


def call(url: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
    """Call the referee and return its JSON answer, turning a refusal or a network failure into RefereeError.

    An answer cut off mid-body or not readable as JSON is a network failure too. The referee records a
    release when it sends the items, so after a failed release only the same spec can fetch them again.
    """
    body = None if data is None else json.dumps(data).encode()
    request = urllib.request.Request(url, body, {"Content-Type": "application/json"} if body else {})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as exc:
        try:
            reason = json.loads(exc.read() or b"{}").get("error", str(exc))
        except (OSError, http.client.HTTPException, ValueError, AttributeError):
            reason = str(exc)
        raise RefereeError(f"the referee at {url} refused: {reason}", refused=True) from exc
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise RefereeError(f"the referee at {url} cannot be reached or sent a broken answer: {exc}") from exc
