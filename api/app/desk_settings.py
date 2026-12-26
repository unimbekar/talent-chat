"""Desk preferences stored in the settings table.

Theme is public. Model names are not returned by the public config. The password
hash never lives here: the public database role can read this table.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.engines import QWEN38_TAG, QWEN4_TAG, engine_for
from app.models import Setting

THEME_KEY = "theme"
BACKDROP_KEY = "backdrop"
MODELS_KEY = "local_models"
CHAT_KEY = "llm_model"
ASSISTANT_KEY = "assistant_model"
JOB_MATCH_TOP_KEY = "job_match_top"
JOB_MATCH_MIN_KEY = "job_match_min_pct"
CAREERS_PAY_KEY = "careers_pay"
BANNER_TEXT_KEY = "banner_text"
BANNER_SPEED_KEY = "banner_speed"
BANNER_ENABLED_KEY = "banner_enabled"

JOB_MATCH_TOP_DEFAULT = 3
JOB_MATCH_MIN_DEFAULT = 75
BANNER_SPEED_DEFAULT = 40
BANNER_SPEED_MIN = 16
BANNER_SPEED_MAX = 80
BANNER_TEXT_MAX = 400
BANNER_TEXT_DEFAULT = (
    "Janus Soft pays 100% of the employee medical, dental, and vision premium"
    "  ·  Unlimited paid time off"
    "  ·  401(k) match of 10% of the employee contribution"
    "  ·  Referral bonus up to $10,000"
    "  ·  Company-paid life insurance and short-term disability"
    "  ·  Up to $3,000 a year for training and tuition"
)

THEMES = ("dark", "light", "mist", "sand", "dusk")
LIGHT_THEMES = ("light", "mist", "sand")
BACKDROPS = ("plain", "operations", "datacenter", "network", "circuit", "workstation")
BACKDROP_DEFAULT = "operations"
TAG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}$")
MAX_MODELS = 24


def _row(session: Session, key: str) -> Setting | None:
    return session.get(Setting, key)


def _value(session: Session, key: str) -> str:
    row = _row(session, key)
    return (row.value or "").strip() if row else ""


def write_setting(session: Session, key: str, value: str, public: bool) -> None:
    row = _row(session, key)
    if row is None:
        session.add(Setting(key=key, value=value, is_public=public))
    else:
        row.value = value
        row.is_public = public


def read_theme(session: Session) -> str:
    value = _value(session, THEME_KEY)
    return value if value in THEMES else "dark"


def read_backdrop(session: Session) -> str:
    value = _value(session, BACKDROP_KEY)
    return value if value in BACKDROPS else BACKDROP_DEFAULT


def _bounded_int(session: Session, key: str, default: int, low: int, high: int) -> int:
    raw = _value(session, key)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    if value < low or value > high:
        return default
    return value


def read_job_match_top(session: Session) -> int:
    return _bounded_int(session, JOB_MATCH_TOP_KEY, JOB_MATCH_TOP_DEFAULT, 1, 10)


def read_job_match_min_pct(session: Session) -> int:
    return _bounded_int(session, JOB_MATCH_MIN_KEY, JOB_MATCH_MIN_DEFAULT, 50, 100)


def read_careers_pay(session: Session) -> bool:
    """Take-home pay stays on until an admin turns it off."""
    value = _value(session, CAREERS_PAY_KEY).lower()
    return value not in {"0", "false", "off", "no"}


def clean_banner_text(raw: str) -> str:
    text = re.sub(r"\s+", " ", (raw or "").strip())
    if len(text) > BANNER_TEXT_MAX:
        raise ValueError(f"Banner text can be at most {BANNER_TEXT_MAX} characters.")
    return text


def read_banner_text(session: Session) -> str:
    row = _row(session, BANNER_TEXT_KEY)
    if row is None:
        return BANNER_TEXT_DEFAULT
    return (row.value or "").strip()


def read_banner_speed(session: Session) -> int:
    return _bounded_int(session, BANNER_SPEED_KEY, BANNER_SPEED_DEFAULT, BANNER_SPEED_MIN, BANNER_SPEED_MAX)


def read_banner_enabled(session: Session) -> bool:
    value = _value(session, BANNER_ENABLED_KEY).lower()
    return value not in {"0", "false", "off", "no"}


def valid_tag(tag: str) -> bool:
    if not TAG.fullmatch(tag):
        return False
    lowered = tag.lower()
    if "://" in tag or ".." in tag or lowered.startswith("http"):
        return False
    return True


def catalog(session: Session) -> list[dict]:
    raw = _value(session, MODELS_KEY)
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(data, list):
        return []
    rows: list[dict] = []
    seen: set[str] = set()
    for item in data:
        if not isinstance(item, dict):
            continue
        tag = str(item.get("tag") or "").strip()
        if not valid_tag(tag) or tag in seen:
            continue
        seen.add(tag)
        rows.append(
            {
                "tag": tag,
                "label": str(item.get("label") or tag)[:80],
                "note": str(item.get("note") or "")[:200],
                "added_at": str(item.get("added_at") or ""),
            }
        )
    return rows


def save_catalog(session: Session, rows: list[dict]) -> None:
    write_setting(session, MODELS_KEY, json.dumps(rows), public=False)


def builtin_models() -> list[dict]:
    return [
        {
            "tag": "qwen3.6:latest",
            "label": "Qwen 3.6",
            "note": "Ollama on this machine. The desk starts on this model.",
            "added_at": "",
            "engine": "ollama",
            "builtin": True,
        },
        {
            "tag": QWEN38_TAG,
            "label": "Qwen 3.8 27B",
            "note": "NVFP4 on this Spark, port 18765. Switching here stops every other chat model.",
            "added_at": "",
            "engine": "vllm",
            "builtin": True,
        },
        {
            "tag": QWEN4_TAG,
            "label": "Qwen 4 35B",
            "note": "Qwen4-35B-A3B in Ollama, about 37 GB. Needs Ollama 0.40.21 or newer. Switching here stops every other chat model.",
            "added_at": "",
            "engine": "ollama",
            "builtin": True,
        },
    ]


def with_running(session: Session, running: str) -> list[dict]:
    rows: list[dict] = []
    seen: set[str] = set()
    for source in (builtin_models(), catalog(session)):
        for row in source:
            if row["tag"] in seen:
                continue
            seen.add(row["tag"])
            item = dict(row)
            item["engine"] = row.get("engine") or engine_for(row["tag"])
            item["builtin"] = bool(row.get("builtin"))
            rows.append(item)
    if valid_tag(running) and running not in seen:
        rows.insert(
            0,
            {
                "tag": running,
                "label": running,
                "note": "Started with the running process.",
                "added_at": "",
                "engine": engine_for(running),
                "builtin": False,
            },
        )
    return rows


def saved_chat_model(session: Session) -> str:
    return _value(session, CHAT_KEY)


def saved_assistant_model(session: Session) -> str:
    return _value(session, ASSISTANT_KEY)


def resolved_chat_model(session: Session, fallback: str) -> str:
    return saved_chat_model(session) or fallback


def add_model(session: Session, tag: str, label: str, note: str) -> dict:
    tag = tag.strip()
    if not valid_tag(tag):
        raise ValueError("Use an Ollama tag such as qwen3.6:latest. Spaces and web addresses are not tags.")
    rows = catalog(session)
    if tag in {row["tag"] for row in builtin_models()} or any(row["tag"] == tag for row in rows):
        raise ValueError("That model is already in the catalog.")
    if len(rows) >= MAX_MODELS:
        raise ValueError("The catalog is full. Remove a model before adding another.")
    row = {
        "tag": tag,
        "label": (label.strip() or tag)[:80],
        "note": note.strip()[:200],
        "added_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    rows.append(row)
    save_catalog(session, rows)
    return row
