"""Independent checker for a binary covering array CA(rows;strength,columns,2)."""

import re
from itertools import combinations


def verify(target: str, candidate: str) -> bool:
    """Require the stated shape and every possible bit pattern on every subset of columns."""
    match = re.fullmatch(r"CA\(([1-9][0-9]*);([1-9][0-9]*),([1-9][0-9]*),2\)", target)
    if not match:
        raise ValueError("expected CA(rows;strength,columns,2)")
    height, strength, width = map(int, match.groups())
    rows = candidate.splitlines()
    if strength > width or len(rows) != height or any(len(row) != width or set(row) - set("01") for row in rows):
        return False
    for columns in combinations(range(width), strength):
        patterns = {tuple(row[i] for i in columns) for row in rows}
        if len(patterns) != 2**strength:
            return False
    return True
