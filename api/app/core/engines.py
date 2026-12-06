"""One chat model at a time.

Qwen 3.6 is an Ollama tag. Qwen 3.8 27B NVFP4 is the vLLM server on port 18765.
Switching unloads every other Ollama model. Stopping that vLLM server is a host
action (scripts/troubleshoot.sh) because this process does not own Docker.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

import httpx

logger = logging.getLogger("talent")

QWEN38_TAG = "nvidia/Qwen3.8-27B-NVFP4"
QWEN4_TAG = "qwen4:35b-a3b"
VLLM_BASE = "http://host.docker.internal:18765/v1"
DOCKER_SOCK = "/var/run/docker.sock"


def host_controls() -> bool:
    """True only in the desk container. Tests leave this unset so they cannot delete or stop models."""
    return os.environ.get("MODEL_CONTROL") == "1"


def engine_for(tag: str) -> str:
    return "vllm" if tag == QWEN38_TAG else "ollama"


def base_for(tag: str, ollama_base: str) -> str:
    if tag == QWEN38_TAG:
        return VLLM_BASE
    return ollama_base


def reasoning_for(tag: str, configured: str) -> str:
    # vLLM rejects Ollama's reasoning_effort field. An empty value omits it.
    if tag == QWEN38_TAG:
        return ""
    return configured


def _root(openai_base: str) -> str:
    root = openai_base.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]
    return root


def ollama_inventory(ollama_base: str) -> tuple[str, dict[str, int]] | None:
    """Ollama version and installed tags with sizes. None when Ollama does not answer."""
    root = _root(ollama_base)
    try:
        version_response = httpx.get(f"{root}/api/version", timeout=2.0)
        tags_response = httpx.get(f"{root}/api/tags", timeout=4.0)
        version_response.raise_for_status()
        tags_response.raise_for_status()
        version = str(version_response.json().get("version") or "")
        sizes: dict[str, int] = {}
        for item in tags_response.json().get("models") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("model") or "").strip()
            if name:
                sizes[name] = int(item.get("size") or 0)
        return version, sizes
    except (httpx.HTTPError, ValueError, TypeError):
        return None


def delete_ollama_model(ollama_base: str, tag: str) -> bool:
    """Remove an Ollama model's files. False when that tag was not stored there."""
    if not host_controls():
        return False
    root = _root(ollama_base)
    try:
        response = httpx.request("DELETE", f"{root}/api/delete", json={"name": tag}, timeout=60.0)
    except httpx.HTTPError:
        logger.warning("could not delete Ollama model %s", tag)
        return False
    return response.status_code == 200


def _docker() -> httpx.Client | None:
    if not host_controls() or not os.path.exists(DOCKER_SOCK):
        return None
    return httpx.Client(transport=httpx.HTTPTransport(uds=DOCKER_SOCK), base_url="http://docker", timeout=60.0)


def stop_vllm_servers(*, remove: bool) -> str:
    """Stop the Qwen 3.8 server so it is not using memory beside another chat model."""
    client = _docker()
    if client is None:
        return ""
    ids: list[str] = []
    try:
        listed = client.get("/containers/json", params={"all": "1"})
        listed.raise_for_status()
        ids = [
            item["Id"]
            for item in listed.json()
            if isinstance(item, dict) and "Qwen3.8-27B-NVFP4" in str(item.get("Command") or "")
        ]
        for container_id in ids:
            client.post(f"/containers/{container_id}/stop", params={"t": "20"})
            if remove:
                client.delete(f"/containers/{container_id}")
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        logger.warning("could not stop the Qwen 3.8 server")
        return ""
    finally:
        client.close()
    if not ids:
        return ""
    if remove:
        return "Qwen 3.8 was stopped and its server container was removed. The image may still use disk."
    return "Qwen 3.8 was stopped so only one model is running."


def release_other_models(ollama_base: str, keep: str | None) -> None:
    """Unload Ollama models other than keep. keep None unloads every loaded model."""
    root = _root(ollama_base)
    try:
        listed = httpx.get(f"{root}/api/ps", timeout=2.0)
        listed.raise_for_status()
        payload = listed.json()
    except (httpx.HTTPError, ValueError):
        return
    models = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(models, list):
        return
    for item in models:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or item.get("model") or "").strip()
        if not name or name == keep:
            continue
        try:
            httpx.post(
                f"{root}/api/generate",
                json={"model": name, "prompt": "", "keep_alive": 0},
                timeout=8.0,
            )
        except httpx.HTTPError:
            logger.warning("could not unload Ollama model %s", name)


def vllm_reachable() -> bool:
    try:
        response = httpx.get(f"{VLLM_BASE}/models", timeout=2.0)
    except httpx.HTTPError:
        return False
    return response.status_code == 200


def switch_note(tag: str, vllm_up: bool) -> str:
    if tag == QWEN38_TAG:
        if vllm_up:
            return "The desk is using Qwen 3.8 27B. Any other Ollama chat model was unloaded."
        return (
            "The desk will call Qwen 3.8 27B. That server is not answering on port 18765 yet. "
            "Run scripts/troubleshoot.sh and start it. Leave every other chat model unloaded."
        )
    if tag == QWEN4_TAG:
        if vllm_up:
            return "The desk is set to Qwen 4 35B. Qwen 3.8 is still loaded on port 18765, so two models are in memory."
        return "The desk is using Qwen 4 35B. Every other chat model was stopped."
    if vllm_up:
        return "The desk is using this Ollama model. Qwen 3.8 is still loaded on port 18765, so two models are in memory."
    return "The desk is using this model. Every other chat model was stopped."


def write_desired(tag: str, base_url: str) -> None:
    directory = Path(os.environ.get("MODEL_STATE_DIR", "/app/runtime"))
    try:
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "desired-model.json").write_text(
            json.dumps({"tag": tag, "engine": engine_for(tag), "base_url": base_url}, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError:
        logger.warning("could not record the selected model for the troubleshoot script")
