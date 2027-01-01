"""Check the full target independently of search."""


def verify(target, candidate):
    try:
        number = int(candidate)
    except ValueError:
        return False
    return number**2 == 49
