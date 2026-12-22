import argparse
import sys

from readtime.counting import count_words
from readtime.timing import clock, seconds


def main(argv: list[str]) -> int:
    """Prints "<N> words, <mm:ss>" for the given file."""
    p = argparse.ArgumentParser(prog="readtime")
    p.add_argument("file")
    p.add_argument("--wpm", type=int, default=150)
    a = p.parse_args(argv)
    try:
        with open(a.file, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        print(f"readtime: cannot read {a.file}: {e.strerror}", file=sys.stderr)
        return 2
    words = count_words(text)
    print(f"{words} words, {clock(seconds(words, a.wpm))}")
    return 0
