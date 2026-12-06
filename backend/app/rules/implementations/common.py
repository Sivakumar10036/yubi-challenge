"""Shared deterministic pattern and contextual negation helpers."""

import re

DEFAULT_NEGATION_PATTERNS = [
    r"\b(?:cannot|can't|couldn't|could not|unable to|not able to|never|do not|don't|won't|will not)\b",
    r"\b(?:subject to|pending|only an underwriter|not permitted to|prohibited from|not a guarantee)\b",
]


def find_non_negated_match(
    text: str,
    patterns: list[str],
    negation_patterns: list[str] | None = None,
    *,
    window_chars: int = 60,
) -> re.Match[str] | None:
    """Return the first regex match not preceded by a contextual negation/disclaimer."""
    negations = negation_patterns if negation_patterns is not None else DEFAULT_NEGATION_PATTERNS
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            prefix_start = max(0, match.start() - window_chars)
            prefix = text[prefix_start : match.start()]
            # Restrict negation check to the current clause after sentence boundaries.
            last_sentence_break = max(prefix.rfind("."), prefix.rfind("!"), prefix.rfind("?"))
            if last_sentence_break != -1:
                prefix = prefix[last_sentence_break + 1 :]
            if any(re.search(neg, prefix, flags=re.IGNORECASE) for neg in negations):
                continue
            return match
    return None


def safe_excerpt(raw_text: str, max_length: int = 280) -> str:
    """Return a clean excerpt from the original turn text."""
    stripped = raw_text.strip()
    if len(stripped) <= max_length:
        return stripped
    return stripped[: max_length - 3].rstrip() + "..."
