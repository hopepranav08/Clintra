"""Citation hygiene: an answer may only cite sources that were actually retrieved."""

import re

# [3] or [2, 5] — but not a Markdown link like [text](url).
_CITE = re.compile(r"(\s*)\[(\d+(?:\s*,\s*\d+)*)\](?!\()")


def clean_citations(text: str, n_sources: int) -> tuple[str, list[int]]:
    """Drop citation numbers outside 1..n_sources. Returns (clean text, removed numbers)."""
    invalid: list[int] = []

    def fix(m: re.Match) -> str:
        nums = [int(x) for x in re.split(r"\s*,\s*", m.group(2))]
        keep = [n for n in nums if 1 <= n <= n_sources]
        invalid.extend(n for n in nums if not 1 <= n <= n_sources)
        if not keep:
            return ""
        return f"{m.group(1)}[{', '.join(map(str, keep))}]"

    return _CITE.sub(fix, text), invalid


def cited_numbers(text: str) -> set[int]:
    found: set[int] = set()
    for m in _CITE.finditer(text):
        found.update(int(x) for x in re.split(r"\s*,\s*", m.group(2)))
    return found
