from .tokenize import words


def summary(text: str) -> str:
    tokens = words(text)
    unique = len(set(tokens))
    return f"{len(tokens)} words, {unique} unique"
