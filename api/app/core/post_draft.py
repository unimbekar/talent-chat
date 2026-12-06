"""Split a free-form job note into a description and skill lines a recruiter can edit."""

import re

from app.core.clearance import is_clearance_only, levels_from_text

# A job created on the desk. The careers crawl does not close it for being absent from the listing.
DESK_SOURCE = "Posted from the desk"

_CODE = re.compile(r"^[A-Z0-9][A-Z0-9 ./_-]{1,39}$")
_BULLET = re.compile(r"^(?:[•\-\*\u2022\u25E6\u2043]|\d+[.)])\s+")
_LABEL = re.compile(r"^(?P<label>[A-Za-z][A-Za-z][A-Za-z \-]{0,40}?)\s*:\s*(?P<rest>.*)$")
_CITIZEN = re.compile(
    r"(?i)\b(?:u\.?s\.?|united states)\s+citizen(?:ship)?(?:\s+is)?(?:\s+required)?\b|\bcitizenship\s+required\b"
)
_ONSITE = re.compile(r"(?i)\s*\(?\s*on (?:the )?customer site\s*\)?")

_REQUIRED = {
    "required skills",
    "mandatory skills",
    "must have",
    "must-have",
    "must have skills",
    "must-have skills",
    "requirements",
}
_DESIRED = {
    "desired skills",
    "nice to have",
    "nice-to-have",
    "nice to have skills",
    "preferred skills",
    "preferred qualifications",
}
_LOCATION = {"location", "work location", "place of performance"}


def clean_code(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip()).upper()


def valid_code(value: str) -> bool:
    code = clean_code(value)
    return bool(_CODE.match(code) and re.search(r"\d", code) and re.search(r"[A-Z]", code))


def candidate_posting(description: str, mandatory: list[str], desired: list[str]) -> str:
    """What a candidate reads: the narrative, then the two skill lists."""
    parts = [description.strip()]
    if mandatory:
        parts.append("Mandatory\n" + "\n".join(f"• {line}" for line in mandatory))
    if desired:
        parts.append("Desired\n" + "\n".join(f"• {line}" for line in desired))
    return "\n\n".join(part for part in parts if part)


def draft_posting(text: str) -> dict:
    """Read a pasted note. Labeled sections win. Nothing is invented."""
    raw = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(raw) < 40:
        raise ValueError("Paste the whole note. A few words is not enough to split into a posting.")
    if len(raw) > 50_000:
        raise ValueError("That note is too long to read as one posting.")

    rows = raw.split("\n")
    first = ""
    start = 0
    for index, row in enumerate(rows):
        if row.strip():
            first = row.strip()
            start = index + 1
            break
    code, title, header_place = _header(first)
    body = rows[start:] if code else rows

    section = "preamble"
    preamble: list[str] = []
    paragraph: list[str] = []
    education = ""
    experience = ""
    skill_summary = ""
    mandatory: list[str] = []
    desired: list[str] = []
    location = ""
    on_customer_site = False
    citizenship = False

    def add_line(bucket: list[str], line: str) -> None:
        nonlocal citizenship
        cleaned = _strip_bullet(line)
        if cleaned and _CITIZEN.search(cleaned):
            citizenship = True
            return
        if not cleaned or is_clearance_only(cleaned):
            return
        bucket.append(cleaned)

    for row in body:
        stripped = row.strip()
        if not stripped:
            if section == "preamble" and paragraph:
                preamble.append(" ".join(paragraph))
                paragraph = []
            continue
        labeled = _LABEL.match(_strip_bullet(stripped))
        if labeled:
            if section == "preamble" and paragraph:
                preamble.append(" ".join(paragraph))
                paragraph = []
            label = re.sub(r"\s+", " ", labeled.group("label")).strip().lower()
            rest = labeled.group("rest").strip()
            kind = _kind(label)
            if kind == "required":
                section = "required"
                if rest:
                    add_line(mandatory, rest)
                continue
            if kind == "desired":
                section = "desired"
                if rest:
                    add_line(desired, rest)
                continue
            if kind == "location":
                found, onsite = _place(rest)
                if found:
                    location = found
                on_customer_site = on_customer_site or onsite
                continue
            if label == "education" and rest:
                education = rest
                continue
            if label == "experience" and rest:
                experience = rest
                continue
            if label == "skills" and rest:
                skill_summary = rest
                continue
        if section == "preamble":
            bare = _strip_bullet(stripped)
            if bare != stripped.strip() or stripped[:1] in "•-*":
                add_line(mandatory, stripped)
            elif _CITIZEN.search(stripped):
                citizenship = True
            else:
                paragraph.append(_strip_bullet(stripped))
            continue
        if section == "required":
            add_line(mandatory, stripped)
        elif section == "desired":
            add_line(desired, stripped)

    if paragraph:
        preamble.append(" ".join(paragraph))

    if not mandatory and skill_summary:
        mandatory.extend(_split_summary(skill_summary))

    mandatory = _unique(mandatory)
    desired = _unique([line for line in desired if line.lower() not in {item.lower() for item in mandatory}])
    clearance, poly = levels_from_text(raw)
    description = _description(preamble, education, experience, on_customer_site, citizenship)
    place = location or header_place
    notes: list[str] = []
    if header_place and location and header_place.lower() not in location.lower():
        notes.append(f"The first line names {header_place}. The location line says {location}.")
    if on_customer_site:
        notes.append("The note says the work is on the customer site. That sentence is in the description.")
    if citizenship:
        notes.append("US citizenship is called out in the description, not as a skill.")
    return {
        "requisition_code": code,
        "title": title,
        "location": place,
        "description": description,
        "mandatory": mandatory,
        "desired": desired,
        "clearance_required": clearance,
        "polygraph_required": poly,
        "citizenship_required": citizenship,
        "notes": notes,
        "funding": "funded",
    }


def _header(line: str) -> tuple[str, str, str]:
    if line.count(",") >= 2:
        code, title, place = [part.strip() for part in line.split(",", 2)]
        if valid_code(code) and title:
            return clean_code(code), title, place
    for mark in (" — ", " – ", " - "):
        if line.count(mark) >= 2:
            code, title, place = [part.strip() for part in line.split(mark, 2)]
            if valid_code(code) and title:
                return clean_code(code), title, place
    return "", "", ""


def _kind(label: str) -> str:
    if label in _REQUIRED:
        return "required"
    if label in _DESIRED:
        return "desired"
    if label in _LOCATION:
        return "location"
    return ""


def _strip_bullet(line: str) -> str:
    return _BULLET.sub("", line.strip()).strip()


def _place(text: str) -> tuple[str, bool]:
    onsite = bool(_ONSITE.search(text or ""))
    cleaned = _ONSITE.sub("", text or "")
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip(" ,;-")
    return cleaned, onsite


def _split_summary(text: str) -> list[str]:
    parts = re.split(r"\s*;\s*|\s*,\s*", text)
    return [part.strip() for part in parts if len(part.strip()) >= 2]


def _unique(lines: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for line in lines:
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(line)
    return out


def _description(
    preamble: list[str],
    education: str,
    experience: str,
    on_customer_site: bool,
    citizenship: bool,
) -> str:
    parts = [block.strip() for block in preamble if block.strip()]
    if education:
        parts.append(f"Education: {education}")
    if experience:
        parts.append(f"Experience: {experience}")
    if on_customer_site:
        parts.append("Work is on the customer site.")
    if citizenship:
        parts.append("US citizenship is required.")
    return "\n\n".join(parts)
