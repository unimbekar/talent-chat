"""Desk settings: theme, and the one local model the desk is allowed to run."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.admin.access import admin_only
from app.admin.routes import _audit
from app.config import get_settings
from app.core.engines import (
    QWEN38_TAG,
    QWEN4_TAG,
    base_for,
    delete_ollama_model,
    engine_for,
    host_controls,
    ollama_inventory,
    reasoning_for,
    release_other_models,
    stop_vllm_servers,
    switch_note,
    vllm_reachable,
    write_desired,
)
from app.core.llm import build_llm_client
from app.desk_settings import (
    ASSISTANT_KEY,
    CAREERS_PAY_KEY,
    CHAT_KEY,
    JOB_MATCH_MIN_KEY,
    JOB_MATCH_TOP_KEY,
    BACKDROP_KEY,
    BANNER_ENABLED_KEY,
    BANNER_SPEED_KEY,
    BANNER_SPEED_MAX,
    BANNER_SPEED_MIN,
    BANNER_TEXT_KEY,
    THEME_KEY,
    add_model,
    catalog,
    clean_banner_text,
    read_backdrop,
    read_banner_enabled,
    read_banner_speed,
    read_banner_text,
    read_careers_pay,
    read_job_match_min_pct,
    read_job_match_top,
    read_theme,
    save_catalog,
    saved_assistant_model,
    saved_chat_model,
    valid_tag,
    with_running,
    write_setting,
)

router = APIRouter(prefix="/admin", tags=["settings"])


class SettingsIn(BaseModel):
    theme: str | None = None
    backdrop: str | None = None
    chat_model: str | None = None
    assistant_model: str | None = None
    job_match_top: int | None = None
    job_match_min_pct: int | None = None
    careers_pay: bool | None = None
    banner_text: str | None = None
    banner_speed: int | None = None
    banner_enabled: bool | None = None


class ModelIn(BaseModel):
    tag: str = Field(min_length=1, max_length=80)
    label: str = Field(default="", max_length=80)
    note: str = Field(default="", max_length=200)


def _running(request: Request) -> tuple[str, str, str]:
    settings = get_settings()
    llm = getattr(request.app.state, "llm", None)
    running = getattr(llm, "model", None) or settings.llm_model
    assistant = getattr(request.app.state, "running_assistant_model", None) or running
    backend = settings.assistant_backend.strip() or settings.llm_backend
    return running, assistant, backend


def _use_model(request: Request, tag: str) -> str:
    """Point answers and the assistant at one model and stop every other chat model."""
    settings = get_settings()
    if settings.llm_backend != "openai_compat":
        return "Saved. This backend keeps the model it started with until the API is rebuilt."
    base = base_for(tag, settings.llm_base_url)
    request.app.state.llm = build_llm_client(
        settings.llm_backend,
        base,
        tag,
        settings.llm_api_key,
        settings.aws_region,
        reasoning_effort=reasoning_for(tag, settings.llm_reasoning_effort),
    )
    request.app.state.assistant_llm = None
    request.app.state.running_model = tag
    request.app.state.running_assistant_model = tag
    if engine_for(tag) == "vllm":
        release_other_models(settings.llm_base_url, None)
        stopped = ""
    else:
        release_other_models(settings.llm_base_url, tag)
        stopped = stop_vllm_servers(remove=False)
    write_desired(tag, base)
    return switch_note(tag, vllm_reachable() and not stopped)


def _with_disk(models: list[dict], ollama_base: str) -> tuple[list[dict], str]:
    inventory = ollama_inventory(ollama_base) if host_controls() else None
    version = ""
    sizes: dict[str, int] = {}
    if inventory is not None:
        version, sizes = inventory
    seen = {row["tag"] for row in models}
    for row in models:
        if row.get("engine") == "vllm":
            row["on_disk"] = True
            row["size_bytes"] = None
        elif inventory is None:
            row["on_disk"] = None
            row["size_bytes"] = None
        else:
            row["on_disk"] = row["tag"] in sizes
            row["size_bytes"] = sizes.get(row["tag"])
    for name, size in sizes.items():
        if name in seen:
            continue
        models.append(
            {
                "tag": name,
                "label": name,
                "note": "Installed in Ollama. Delete removes the files from this machine.",
                "added_at": "",
                "engine": "ollama",
                "builtin": False,
                "on_disk": True,
                "size_bytes": size,
            }
        )
    return models, version


def snapshot(request: Request, session: Session, switch_note_text: str = "") -> dict:
    settings = get_settings()
    running, running_assistant, backend = _running(request)
    chat = saved_chat_model(session) or running
    assistant = saved_assistant_model(session) or chat
    models, ollama_version = _with_disk(with_running(session, running), settings.llm_base_url)
    return {
        "theme": read_theme(session),
        "backdrop": read_backdrop(session),
        "models": models,
        "chat_model": chat,
        "assistant_model": assistant,
        "running_model": running,
        "running_assistant_model": running_assistant,
        "llm_backend": backend,
        "embedding_model": settings.embedding_model,
        "ollama_version": ollama_version,
        "deploy_required": chat != running or assistant != running_assistant,
        "deploy_command": "docker compose up -d --build api",
        "job_match_top": read_job_match_top(session),
        "job_match_min_pct": read_job_match_min_pct(session),
        "careers_pay": read_careers_pay(session),
        "banner_text": read_banner_text(session),
        "banner_speed": read_banner_speed(session),
        "banner_enabled": read_banner_enabled(session),
        "switch_note": switch_note_text,
    }


@router.get("/settings")
def get_settings_view(request: Request, session: Session = Depends(admin_only("settings"))):
    return snapshot(request, session)


@router.put("/settings")
def put_settings(body: SettingsIn, request: Request, session: Session = Depends(admin_only("settings"))):
    if body.theme is not None:
        from app.desk_settings import THEMES

        if body.theme not in THEMES:
            raise HTTPException(status_code=422, detail="Choose one of the listed backgrounds.")
        write_setting(session, THEME_KEY, body.theme, public=True)
        _audit(session, "settings", outcome=f"theme:{body.theme}")
    if body.backdrop is not None:
        from app.desk_settings import BACKDROPS

        if body.backdrop not in BACKDROPS:
            raise HTTPException(status_code=422, detail="Choose one of the listed scenes.")
        write_setting(session, BACKDROP_KEY, body.backdrop, public=True)
        _audit(session, "settings", outcome=f"backdrop:{body.backdrop}")
    running, _assistant, _backend = _running(request)
    known = {row["tag"] for row in with_running(session, running)}
    note = ""
    if body.chat_model is not None:
        tag = body.chat_model.strip()
        if not valid_tag(tag) or tag not in known:
            raise HTTPException(status_code=400, detail="Choose a model from the catalog.")
        other = (body.assistant_model or "").strip()
        if other and other != tag:
            raise HTTPException(status_code=400, detail="The assistant uses the same model. Only one model runs at a time.")
        if host_controls() and engine_for(tag) == "ollama":
            inventory = ollama_inventory(get_settings().llm_base_url)
            if inventory is not None and tag not in inventory[1]:
                version = inventory[0] or "the installed release"
                hint = ""
                if tag == QWEN4_TAG:
                    hint = " Qwen 4 needs Ollama 0.40.21 or newer."
                raise HTTPException(
                    status_code=400,
                    detail=f"{tag} is not on this machine.{hint} Ollama is {version}. Pull it with: ollama pull {tag}",
                )
        write_setting(session, CHAT_KEY, tag, public=False)
        write_setting(session, ASSISTANT_KEY, "", public=False)
        _audit(session, "settings", outcome=f"chat_model:{tag}")
    elif body.assistant_model is not None:
        tag = body.assistant_model.strip()
        chat = saved_chat_model(session) or running
        if tag and tag != chat:
            raise HTTPException(status_code=400, detail="The assistant uses the same model. Only one model runs at a time.")
        write_setting(session, ASSISTANT_KEY, "", public=False)
        _audit(session, "settings", outcome="assistant_model:same")
    if body.job_match_top is not None:
        if body.job_match_top < 1 or body.job_match_top > 10:
            raise HTTPException(status_code=422, detail="Top matches is a whole number from 1 to 10.")
        write_setting(session, JOB_MATCH_TOP_KEY, str(body.job_match_top), public=False)
        _audit(session, "settings", outcome=f"job_match_top:{body.job_match_top}")
    if body.job_match_min_pct is not None:
        if body.job_match_min_pct < 50 or body.job_match_min_pct > 100:
            raise HTTPException(status_code=422, detail="Minimum match is a percent from 50 to 100.")
        write_setting(session, JOB_MATCH_MIN_KEY, str(body.job_match_min_pct), public=False)
        _audit(session, "settings", outcome=f"job_match_min_pct:{body.job_match_min_pct}")
    if body.careers_pay is not None:
        write_setting(session, CAREERS_PAY_KEY, "1" if body.careers_pay else "0", public=True)
        _audit(session, "settings", outcome=f"careers_pay:{'on' if body.careers_pay else 'off'}")
    if body.banner_text is not None:
        try:
            text = clean_banner_text(body.banner_text)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        write_setting(session, BANNER_TEXT_KEY, text, public=True)
        _audit(session, "settings", outcome="banner_text")
    if body.banner_speed is not None:
        if body.banner_speed < BANNER_SPEED_MIN or body.banner_speed > BANNER_SPEED_MAX:
            raise HTTPException(
                status_code=422,
                detail=f"Banner speed is a whole number of seconds from {BANNER_SPEED_MIN} to {BANNER_SPEED_MAX}.",
            )
        write_setting(session, BANNER_SPEED_KEY, str(body.banner_speed), public=True)
        _audit(session, "settings", outcome=f"banner_speed:{body.banner_speed}")
    if body.banner_enabled is not None:
        write_setting(session, BANNER_ENABLED_KEY, "1" if body.banner_enabled else "0", public=True)
        _audit(session, "settings", outcome=f"banner_enabled:{'on' if body.banner_enabled else 'off'}")
    if body.chat_model is not None:
        note = _use_model(request, body.chat_model.strip())
    session.commit()
    return snapshot(request, session, note)


@router.post("/settings/models")
def create_model(body: ModelIn, request: Request, session: Session = Depends(admin_only("settings"))):
    try:
        row = add_model(session, body.tag, body.label, body.note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    _audit(session, "settings", outcome=f"model_added:{row['tag']}")
    session.commit()
    return snapshot(request, session)


@router.delete("/settings/models")
def delete_model(tag: str, request: Request, session: Session = Depends(admin_only("settings"))):
    tag = tag.strip()
    running, running_assistant, _backend = _running(request)
    if tag == running or tag == running_assistant:
        raise HTTPException(status_code=409, detail="That model is in use. Switch to another model before deleting it.")
    settings = get_settings()
    known = {row["tag"] for row in with_running(session, running)}
    inventory = ollama_inventory(settings.llm_base_url) if host_controls() else None
    installed = inventory[1] if inventory else {}
    if tag not in known and tag not in installed and tag != QWEN38_TAG:
        raise HTTPException(status_code=404, detail="That model is not in the catalog.")
    if tag == QWEN38_TAG:
        note = stop_vllm_servers(remove=True) or "Qwen 3.8 is not the running model. No server container was found to remove."
    else:
        freed = delete_ollama_model(settings.llm_base_url, tag)
        note = "Deleted from this machine. The disk space is free." if freed else "Removed from the list."
    rows = [row for row in catalog(session) if row["tag"] != tag]
    if len(rows) != len(catalog(session)):
        save_catalog(session, rows)
    if saved_chat_model(session) == tag:
        write_setting(session, CHAT_KEY, running, public=False)
    if saved_assistant_model(session) == tag:
        write_setting(session, ASSISTANT_KEY, "", public=False)
    _audit(session, "settings", outcome=f"model_removed:{tag}")
    session.commit()
    return snapshot(request, session, note)
