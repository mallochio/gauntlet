"""Values a split computes from its items, kept while the items cannot have changed.

Items that are exact str, int, float, bool, or None, or tuples of them, cannot change, so their values are kept
for good. Items that are plain data, the same scalars inside exact dicts with str keys, lists, and tuples, can
change in place, so their values are kept with the SHA-256 of ``marshal.dumps(items, 2)`` taken before them and
reused only while the items marshal to the same digest. Version 2 writes each plain value's exact type and value,
dict order included, and refuses subclasses of these types, so the same bytes mean the same plain items. The
first request for a value takes no snapshot, so a value asked for once costs what it did. Other items, such as
objects, are read again on every call, as before.
"""

from __future__ import annotations

import hashlib
import marshal
from collections.abc import Callable, Hashable
from itertools import chain, compress
from typing import Any, TypeVar

from gauntlet.fingerprint import SCALAR_TYPES, immutable

T = TypeVar("T")
_CONTAINERS = frozenset({dict, list, tuple})
_PLAIN = SCALAR_TYPES | _CONTAINERS
_STR = frozenset({str})
_DEPTH = 32


def is_plain(items: Any) -> bool:
    """Return whether every value is plain data nested at most ``_DEPTH`` levels deep, checked one level at a time."""
    level = list(items)
    for _ in range(_DEPTH):
        types = list(map(type, level))
        if not _PLAIN.issuperset(types):
            return False
        nested = list(compress(level, map(_CONTAINERS.__contains__, types)))
        if not nested:
            return True
        dicts = [value for value in nested if type(value) is dict]
        if not _STR.issuperset(map(type, chain.from_iterable(dicts))):
            return False
        level = list(chain.from_iterable(value.values() if type(value) is dict else value for value in nested))
    return False


def _snapshot(items: Any) -> bytes | None:
    """Return the SHA-256 of the items' marshal bytes, or ``None`` when marshal refuses them."""
    try:
        return hashlib.sha256(marshal.dumps(items, 2)).digest()
    except ValueError:
        return None


class SplitMemo:
    """The values kept for one items object, and what makes them still hold."""

    def __init__(self, items: Any) -> None:
        """Start with nothing asked for and nothing kept."""
        self.items = items
        self.fixed = SCALAR_TYPES.issuperset(map(type, items)) or all(map(immutable, items))
        self.asked: set[Hashable] = set()
        self.loose = False
        self.digest: bytes | None = None
        self.values: dict[Hashable, Any] = {}

    def get(self, name: Hashable, compute: Callable[[], T], *, plain: bool = True) -> T:
        """Return the value kept under ``name`` while the items hold, else ``compute()``.

        With ``plain=False`` the value is kept only for items that cannot change, for a value cheaper to take
        again than to check.
        """
        if not self.fixed:
            first = name not in self.asked
            self.asked.add(name)
            if first or not plain or not self._unchanged():
                return compute()
        if name not in self.values:
            self.values[name] = compute()
        return self.values[name]

    def _unchanged(self) -> bool:
        """Return whether the items still marshal to the kept digest, taking a new one when they are plain."""
        if self.loose:
            return False
        digest = _snapshot(self.items)
        if digest is not None and digest == self.digest:
            return True
        self.values.clear()
        if digest is None or not is_plain(self.items):
            self.loose = True
            return False
        self.digest = digest
        return True
