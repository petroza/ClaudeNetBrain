import re

_DIRECTION = re.compile(r"\[[^\]]*\]")
_WORD = re.compile(r"\w+(?:['’-]\w+)*")


def count_words(text: str) -> int:
    """Number of spoken words; [stage directions] are not counted."""
    return len(_WORD.findall(_DIRECTION.sub(" ", text)))
