import re

_WORD = re.compile(r"[a-z0-9']+")


def words(text: str) -> list[str]:
    """Lower-cased words, keeping apostrophes inside words."""
    return [w.strip("'") for w in _WORD.findall(text.lower()) if w.strip("'")]
