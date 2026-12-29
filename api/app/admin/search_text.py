"""Fold recruiter search text so role plurals and spaced cyber phrases still match."""

from __future__ import annotations

import re

from app.core.labor import categories_for_question

_STOP = {
    "a",
    "all",
    "an",
    "and",
    "any",
    "are",
    "candidate",
    "candidates",
    "find",
    "for",
    "in",
    "list",
    "me",
    "of",
    "people",
    "person",
    "please",
    "show",
    "the",
    "who",
    "with",
}
_ROLE_WORDS = {
    "admin",
    "admins",
    "administrator",
    "administrators",
    "analyst",
    "analysts",
    "architect",
    "architects",
    "consultant",
    "consultants",
    "developer",
    "developers",
    "engineer",
    "engineers",
    "integrator",
    "integrators",
    "manager",
    "managers",
    "scientist",
    "scientists",
    "specialist",
    "specialists",
    "tester",
    "testers",
    "writer",
    "writers",
}


def fold(text: str) -> str:
    folded = re.sub(r"[^a-z0-9]+", " ", (text or "").lower())
    folded = re.sub(r"\bcyber\s+security\b", "cybersecurity", folded)
    return re.sub(r"\s+", " ", folded).strip()


def stem(word: str) -> str:
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def tokens(query: str) -> list[str]:
    return [stem(word) for word in fold(query).split() if word not in _STOP and len(word) > 1]


def blob_matches(blob: str, query: str) -> bool:
    wanted = tokens(query)
    if not wanted:
        return True
    folded = fold(blob)
    compact = folded.replace(" ", "")
    stemmed = " ".join(stem(word) for word in folded.split())
    return all(token in stemmed or token in folded or token in compact for token in wanted)


def role_labels(query: str) -> list[str]:
    return categories_for_question(query)


def labor_matches(labor: str, title: str, query: str) -> bool:
    labels = role_labels(query)
    if not labels:
        return False
    hay = fold(f"{labor} {title}")
    compact = hay.replace(" ", "")
    return any(fold(label) in hay or fold(label).replace(" ", "") in compact for label in labels)


def leftover_tokens(query: str) -> list[str]:
    """Query words that are not the role itself, such as a name or a state."""
    labels = role_labels(query)
    if not labels:
        return tokens(query)
    role_bits = set()
    for label in labels:
        role_bits.update(tokens(label))
    role_bits.update(stem(word) for word in _ROLE_WORDS)
    role_bits.update({"cybersecurity", "cyber", "security"})
    return [token for token in tokens(query) if token not in role_bits]
