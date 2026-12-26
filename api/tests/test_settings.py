"""Desk settings: theme is public, model names stay off the public config, and one saved model is the model that runs."""

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import get_settings
from app.db import admin_session
from app.main import create_app
from tests.fakes import RecordingEmbedder, RecordingLLM


def _client() -> TestClient:
    app = create_app()
    client = TestClient(app)
    client.__enter__()
    app.state.llm = RecordingLLM()
    app.state.llm.model = "qwen3.6:latest"
    app.state.running_model = "qwen3.6:latest"
    app.state.running_assistant_model = "qwen3.6:latest"
    app.state.embedder = RecordingEmbedder()
    return client


def _clear() -> None:
    session = admin_session()
    session.execute(text("DELETE FROM settings WHERE key IN ('theme', 'backdrop', 'banner_text', 'banner_speed', 'banner_enabled', 'local_models', 'llm_model', 'assistant_model', 'job_match_top', 'job_match_min_pct', 'careers_pay')"))
    session.commit()
    session.close()


def test_login_options_do_not_name_the_account(db):
    client = _client()
    options = client.get("/admin/login/options")
    assert options.status_code == 200
    body = options.json()
    assert "local_email" not in body
    assert "admin@janus-soft.com" not in str(body)
    assert "password" in body


def test_theme_is_public_and_models_are_not(db):
    _clear()
    try:
        client = _client()
        assert client.get("/public/config").json()["theme"] == "dark"
        assert client.get("/admin/settings").status_code == 401
        assert client.post("/admin/login", json={"email": "admin@janus-soft.com", "password": "correct-horse"}).status_code == 200

        bad = client.put("/admin/settings", json={"theme": "sepia"})
        assert bad.status_code == 422

        saved = client.put("/admin/settings", json={"theme": "light"})
        assert saved.status_code == 200
        assert saved.json()["theme"] == "light"
        public = client.get("/public/config").json()
        assert public["theme"] == "light"
        mist = client.put("/admin/settings", json={"theme": "mist"})
        assert mist.status_code == 200
        assert mist.json()["theme"] == "mist"
        assert client.get("/public/config").json()["theme"] == "mist"
        assert "models" not in public
        assert "llm_model" not in public
        assert "qwen" not in str(public)

        client.put("/admin/settings", json={"theme": "dark"})
    finally:
        _clear()


def test_backdrop_is_public_and_combines_with_theme(db):
    del db
    _clear()
    try:
        client = _client()
        public = client.get("/public/config").json()
        assert public["backdrop"] == "operations"
        assert public["theme"] == "dark"
        assert client.put("/admin/settings", json={"backdrop": "circuit"}).status_code == 401
        assert client.post("/admin/login", json={"email": "admin@janus-soft.com", "password": "correct-horse"}).status_code == 200

        bad = client.put("/admin/settings", json={"backdrop": "forest"})
        assert bad.status_code == 422

        saved = client.put("/admin/settings", json={"theme": "mist", "backdrop": "datacenter"})
        assert saved.status_code == 200, saved.text
        assert saved.json()["theme"] == "mist"
        assert saved.json()["backdrop"] == "datacenter"
        public = client.get("/public/config").json()
        assert public["theme"] == "mist"
        assert public["backdrop"] == "datacenter"
        assert "models" not in public

        plain = client.put("/admin/settings", json={"backdrop": "plain"})
        assert plain.status_code == 200
        assert client.get("/public/config").json()["backdrop"] == "plain"
    finally:
        _clear()


def test_admin_can_hide_take_home_pay(db):
    del db
    _clear()
    try:
        client = _client()
        assert client.get("/public/config").json()["careers_pay"] is True
        shown = client.post("/public/pay", json={"salary": 165000})
        assert shown.status_code == 200, shown.text
        assert client.put("/admin/settings", json={"careers_pay": False}).status_code == 401
        assert client.post("/admin/login", json={"email": "admin@janus-soft.com", "password": "correct-horse"}).status_code == 200
        saved = client.put("/admin/settings", json={"careers_pay": False})
        assert saved.status_code == 200, saved.text
        assert saved.json()["careers_pay"] is False
        assert client.get("/public/config").json()["careers_pay"] is False
        hidden = client.post("/public/pay", json={"salary": 165000})
        assert hidden.status_code == 404
        assert "bill_rate" not in hidden.text
        restored = client.put("/admin/settings", json={"careers_pay": True})
        assert restored.json()["careers_pay"] is True
        assert client.post("/public/pay", json={"salary": 165000}).status_code == 200
    finally:
        _clear()


def test_banner_is_public_and_admin_can_change_it(db):
    del db
    _clear()
    try:
        client = _client()
        public = client.get("/public/config").json()
        assert public["banner_enabled"] is True
        assert public["banner_speed"] == 40
        assert "100%" in public["banner_text"]
        assert "Unlimited paid time off" in public["banner_text"]
        assert client.put("/admin/settings", json={"banner_text": "Quiet line"}).status_code == 401
        assert client.post("/admin/login", json={"email": "admin@janus-soft.com", "password": "correct-horse"}).status_code == 200

        too_fast = client.put("/admin/settings", json={"banner_speed": 8})
        assert too_fast.status_code == 422
        too_long = client.put("/admin/settings", json={"banner_text": "x" * 401})
        assert too_long.status_code == 422

        saved = client.put(
            "/admin/settings",
            json={"banner_text": "  Company-paid health  ·  Unlimited paid time off  ", "banner_speed": 28, "banner_enabled": True},
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["banner_text"] == "Company-paid health · Unlimited paid time off"
        assert saved.json()["banner_speed"] == 28
        public = client.get("/public/config").json()
        assert public["banner_text"] == "Company-paid health · Unlimited paid time off"
        assert public["banner_speed"] == 28
        assert public["banner_enabled"] is True
        assert "models" not in public

        hidden = client.put("/admin/settings", json={"banner_enabled": False})
        assert hidden.status_code == 200
        assert client.get("/public/config").json()["banner_enabled"] is False
    finally:
        _clear()


def test_added_model_waits_for_the_next_process(db):
    _clear()
    try:
        client = _client()
        assert client.post("/admin/login", json={"email": "admin@janus-soft.com", "password": "correct-horse"}).status_code == 200
        view = client.get("/admin/settings").json()
        assert view["running_model"] == "qwen3.6:latest"
        assert view["deploy_required"] is False
        assert "nvidia/Qwen3.8-27B-NVFP4" in [row["tag"] for row in view["models"]]
        assert "qwen4:35b-a3b" in [row["tag"] for row in view["models"]]

        rejected = client.post("/admin/settings/models", json={"tag": "not a model", "label": "Bad"})
        assert rejected.status_code == 400
        assert client.post("/admin/settings/models", json={"tag": "http://weights.example/x"}).status_code == 400

        added = client.post(
            "/admin/settings/models",
            json={"tag": "llama3.2:latest", "label": "Llama 3.2", "note": "Local answers"},
        )
        assert added.status_code == 200
        tags = [row["tag"] for row in added.json()["models"]]
        assert "llama3.2:latest" in tags
        assert added.json()["running_model"] == "qwen3.6:latest"
        assert added.json()["deploy_required"] is False

        chosen = client.put("/admin/settings", json={"chat_model": "llama3.2:latest", "assistant_model": "llama3.2:latest"})
        assert chosen.status_code == 200
        body = chosen.json()
        assert body["chat_model"] == "llama3.2:latest"
        assert body["assistant_model"] == "llama3.2:latest"
        assert body["running_model"] == "llama3.2:latest"
        assert body["running_assistant_model"] == "llama3.2:latest"
        assert body["deploy_required"] is False

        app = create_app()
        with TestClient(app):
            assert app.state.llm.model == "llama3.2:latest"
            assert app.state.llm.base_url == get_settings().llm_base_url.rstrip("/")
            assert app.state.running_assistant_model == "llama3.2:latest"

        split = client.put("/admin/settings", json={"chat_model": "qwen3.6:latest", "assistant_model": "llama3.2:latest"})
        assert split.status_code == 400

        missing = client.put("/admin/settings", json={"chat_model": "missing:latest"})
        assert missing.status_code == 400
        assert client.delete("/admin/settings/models", params={"tag": "llama3.2:latest"}).status_code == 409
        kept = client.delete("/admin/settings/models", params={"tag": "qwen3.6:latest"})
        assert kept.status_code == 200
        assert "qwen3.6:latest" in [row["tag"] for row in kept.json()["models"]]
        back = client.put("/admin/settings", json={"chat_model": "qwen3.6:latest", "assistant_model": ""})
        assert back.status_code == 200
        assert back.json()["running_model"] == "qwen3.6:latest"
        removed = client.delete("/admin/settings/models", params={"tag": "llama3.2:latest"})
        assert removed.status_code == 200
        assert removed.json()["chat_model"] == "qwen3.6:latest"
        assert removed.json()["deploy_required"] is False
    finally:
        _clear()


def test_deleting_a_model_removes_its_files(db, monkeypatch):
    _clear()
    try:
        monkeypatch.setenv("MODEL_CONTROL", "1")
        removed: list[str] = []
        monkeypatch.setattr("app.admin.settings_routes.delete_ollama_model", lambda base, tag: removed.append(tag) or True)
        monkeypatch.setattr("app.admin.settings_routes.stop_vllm_servers", lambda **kwargs: "")
        monkeypatch.setattr("app.admin.settings_routes.ollama_inventory", lambda base: ("0.32.9", {}))
        client = _client()
        assert client.post("/admin/login", json={"email": "admin@janus-soft.com", "password": "correct-horse"}).status_code == 200
        assert client.post("/admin/settings/models", json={"tag": "llama3.2:latest", "label": "Llama"}).status_code == 200
        deleted = client.delete("/admin/settings/models", params={"tag": "llama3.2:latest"})
        assert deleted.status_code == 200
        assert removed == ["llama3.2:latest"]
        assert "disk space is free" in deleted.json()["switch_note"]
        blocked = client.put("/admin/settings", json={"chat_model": "qwen4:35b-a3b", "assistant_model": ""})
        assert blocked.status_code == 400
        assert "0.40.21" in blocked.json()["detail"]
        assert client.get("/admin/settings").json()["running_model"] == "qwen3.6:latest"
    finally:
        _clear()


def test_qwen38_switches_the_running_model(db):
    _clear()
    try:
        client = _client()
        assert client.post("/admin/login", json={"email": "admin@janus-soft.com", "password": "correct-horse"}).status_code == 200
        tag = "nvidia/Qwen3.8-27B-NVFP4"
        chosen = client.put("/admin/settings", json={"chat_model": tag, "assistant_model": ""})
        assert chosen.status_code == 200
        body = chosen.json()
        assert body["chat_model"] == tag
        assert body["assistant_model"] == tag
        assert body["running_model"] == tag
        assert body["running_assistant_model"] == tag
        assert "Qwen 3.8" in body["switch_note"]

        app = create_app()
        with TestClient(app):
            assert app.state.llm.model == tag
            assert app.state.llm.base_url == "http://host.docker.internal:18765/v1"
            assert app.state.assistant_llm is None
            assert app.state.running_assistant_model == tag
    finally:
        _clear()
