import math


def seconds(words: int, wpm: int = 150) -> int:
    """Reading time in whole seconds, rounded up."""
    if wpm <= 0:
        raise ValueError("wpm must be positive")
    if words < 0:
        raise ValueError("words must not be negative")
    return math.ceil(words * 60 / wpm)


def clock(seconds: int) -> str:
    """Formats seconds as mm:ss."""
    return f"{seconds // 60:02d}:{seconds % 60:02d}"
