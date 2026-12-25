"""Skew limits simulated ahead of time for common ladders, so a verdict need not simulate them.

:func:`gauntlet.skew.simulated_limits` takes about 0.1 s for six seeds at three rungs and 3 s for 300, once
per process, and the simulation CLIs pay it in every process they start. This table holds its exact results, as
``float.hex`` strings, for one, two, and three rungs of each count in ``SEED_COUNTS``: every count from 3 to 12,
which covers the examples, docs, and simulation defaults, plus 20 and the spillover brief's 60. A run that ends
early pools fewer rungs, so each count appears at every length. Other rung sizes are simulated as before.

The simulation's floats depend on the Python version, because 3.10's ``sample_sd`` rounds differently, and on
the C math library behind ``random.gauss`` and ``**``. The table is keyed by version group and read only where
its entries were checked: CPython 3.10 to 3.15 on x86-64 Linux with glibc. The tests recompute every entry and
require the same bits, so a change to the simulation fails them instead of serving stale limits. After such a
change, call :func:`gauntlet.skew.print_table_group` on Python 3.10 and on a later version and paste each group
here.
"""

from __future__ import annotations

import os
import sys

SEED_COUNTS = (3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 20, 60)
_LAST_CHECKED_MINOR = 15

_LIMITS: dict[str, dict[tuple[int, ...], tuple[str, str]]] = {
    "3.10": {
        (3, 3, 3): ("0x1.407cd78c6de71p-1", "0x1.7f9c4f7fa38b3p+1"),
        (4, 4): ("0x1.d3fef627df501p-1", "0x1.5bc3373736c5dp+1"),
        (4, 4, 4): ("0x1.86ac5666a613ap-1", "0x1.a291d94977583p+1"),
        (5, 5): ("0x1.dcd4dfb0b1618p-1", "0x1.6102d5ce6aedap+1"),
        (5, 5, 5): ("0x1.834eb9a490d48p-1", "0x1.9d2bb0fd952abp+1"),
        (6, 6): ("0x1.e924b9a4b4058p-1", "0x1.4de599be5123fp+1"),
        (6, 6, 6): ("0x1.95151e50e8886p-1", "0x1.7ddee08352446p+1"),
        (7, 7): ("0x1.fa6f90f2ef94fp-1", "0x1.46ffc7eabb5f5p+1"),
        (7, 7, 7): ("0x1.a4f92dfef0fdcp-1", "0x1.735931701a400p+1"),
        (8,): ("0x1.683d42cb12ebdp+0", "0x1.07bc1a03dfabdp+1"),
        (8, 8): ("0x1.ec3000b92f1a5p-1", "0x1.3695d2ea01223p+1"),
        (8, 8, 8): ("0x1.91b63f6a60d97p-1", "0x1.528b46a39147ap+1"),
        (9,): ("0x1.5a6dfb2a53ce7p+0", "0x1.f762b40bf2a4dp+0"),
        (9, 9): ("0x1.ee5ec776c6f96p-1", "0x1.2a6609650046fp+1"),
        (9, 9, 9): ("0x1.8d0313266b0aap-1", "0x1.3f5ebf01a49f1p+1"),
        (10,): ("0x1.59bedc55c821dp+0", "0x1.ef704d174f09ap+0"),
        (10, 10): ("0x1.de330b4dab617p-1", "0x1.181e38b63b42cp+1"),
        (10, 10, 10): ("0x1.809fd2946ff25p-1", "0x1.278a31c7b7e5cp+1"),
        (11,): ("0x1.4c6b2994baa15p+0", "0x1.eb84cd2951231p+0"),
        (11, 11): ("0x1.d22b028acceb9p-1", "0x1.0c581a7c9039bp+1"),
        (11, 11, 11): ("0x1.6d3bac8eb3527p-1", "0x1.1b4a449600ed2p+1"),
        (12,): ("0x1.3e1a035913e78p+0", "0x1.db341dab08abcp+0"),
        (12, 12): ("0x1.cd9168ac280acp-1", "0x1.0022b74b863cep+1"),
        (12, 12, 12): ("0x1.710e8c69c6edap-1", "0x1.024bf24e35dcep+1"),
        (20,): ("0x1.19db08b816c18p+0", "0x1.a376f13fa0791p+0"),
        (20, 20): ("0x1.83c289225e506p-1", "0x1.87f0b0b90e75ap+0"),
        (20, 20, 20): ("0x1.4127469dbea79p-1", "0x1.73958fc98b903p+0"),
        (60,): ("0x1.58314ad66cfc2p-1", "0x1.15fd04c8e99a5p+0"),
        (60, 60): ("0x1.d980a53a1e8f2p-2", "0x1.ae5f5fbfa14f2p-1"),
        (60, 60, 60): ("0x1.92366f086d5dap-2", "0x1.79869bfec1794p-1"),
    },
    "3.11": {
        (3, 3, 3): ("0x1.407cd78c6de71p-1", "0x1.7f9c4f7fa38b3p+1"),
        (4, 4): ("0x1.d3fef627df501p-1", "0x1.5bc3373736c5dp+1"),
        (4, 4, 4): ("0x1.86ac5666a613bp-1", "0x1.a291d94977583p+1"),
        (5, 5): ("0x1.dcd4dfb0b1618p-1", "0x1.6102d5ce6aedap+1"),
        (5, 5, 5): ("0x1.834eb9a490d48p-1", "0x1.9d2bb0fd952abp+1"),
        (6, 6): ("0x1.e924b9a4b4056p-1", "0x1.4de599be5123fp+1"),
        (6, 6, 6): ("0x1.95151e50e8886p-1", "0x1.7ddee08352446p+1"),
        (7, 7): ("0x1.fa6f90f2ef94fp-1", "0x1.46ffc7eabb5f5p+1"),
        (7, 7, 7): ("0x1.a4f92dfef0fdbp-1", "0x1.735931701a400p+1"),
        (8,): ("0x1.683d42cb12ebdp+0", "0x1.07bc1a03dfabdp+1"),
        (8, 8): ("0x1.ec3000b92f1a6p-1", "0x1.3695d2ea01223p+1"),
        (8, 8, 8): ("0x1.91b63f6a60d96p-1", "0x1.528b46a39147ap+1"),
        (9,): ("0x1.5a6dfb2a53ce9p+0", "0x1.f762b40bf2a4dp+0"),
        (9, 9): ("0x1.ee5ec776c6f96p-1", "0x1.2a6609650046fp+1"),
        (9, 9, 9): ("0x1.8d0313266b0aap-1", "0x1.3f5ebf01a49f1p+1"),
        (10,): ("0x1.59bedc55c821dp+0", "0x1.ef704d174f09ap+0"),
        (10, 10): ("0x1.de330b4dab617p-1", "0x1.181e38b63b42cp+1"),
        (10, 10, 10): ("0x1.809fd2946ff25p-1", "0x1.278a31c7b7e5cp+1"),
        (11,): ("0x1.4c6b2994baa15p+0", "0x1.eb84cd2951231p+0"),
        (11, 11): ("0x1.d22b028accebap-1", "0x1.0c581a7c9039bp+1"),
        (11, 11, 11): ("0x1.6d3bac8eb3527p-1", "0x1.1b4a449600ed2p+1"),
        (12,): ("0x1.3e1a035913e78p+0", "0x1.db341dab08abcp+0"),
        (12, 12): ("0x1.cd9168ac280acp-1", "0x1.0022b74b863cep+1"),
        (12, 12, 12): ("0x1.710e8c69c6edap-1", "0x1.024bf24e35dcep+1"),
        (20,): ("0x1.19db08b816c18p+0", "0x1.a376f13fa0791p+0"),
        (20, 20): ("0x1.83c289225e506p-1", "0x1.87f0b0b90e75ap+0"),
        (20, 20, 20): ("0x1.4127469dbea79p-1", "0x1.73958fc98b903p+0"),
        (60,): ("0x1.58314ad66cfc2p-1", "0x1.15fd04c8e99a5p+0"),
        (60, 60): ("0x1.d980a53a1e8f2p-2", "0x1.ae5f5fbfa14f2p-1"),
        (60, 60, 60): ("0x1.92366f086d5dap-2", "0x1.79869bfec1794p-1"),
    },
}


def version_group() -> str | None:
    """Return this interpreter's key in the table, or None where the table's entries were never checked."""
    if sys.implementation.name != "cpython" or sys.platform != "linux" or os.uname().machine != "x86_64":
        return None
    if not (3, 10) <= sys.version_info[:2] <= (3, _LAST_CHECKED_MINOR):
        return None
    try:
        libc = os.confstr("CS_GNU_LIBC_VERSION")
    except (ValueError, OSError):
        return None
    if libc is None or not libc.startswith("glibc "):
        return None
    return "3.10" if sys.version_info < (3, 11) else "3.11"


def stored_limits(sizes: tuple[int, ...]) -> tuple[float, float] | None:
    """Return the stored limits for these sorted rung sizes, or None when the table does not hold them here."""
    group = version_group()
    entry = None if group is None else _LIMITS[group].get(sizes)
    if entry is None:
        return None
    return float.fromhex(entry[0]), float.fromhex(entry[1])
