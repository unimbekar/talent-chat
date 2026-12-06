"""Admin chat uses the running model and does not call desk tools."""

from fastapi.testclient import TestClient

from app.core.llm import ChatEvent, OpenAICompatClient
from app.main import create_app
from tests.fakes import RecordingEmbedder, ScriptedChatLLM


def _client() -> tuple[TestClient, object]:
    app = create_app()
    client = TestClient(app)
    client.__enter__()
    llm = ScriptedChatLLM([[ChatEvent("text", text="17 times 19 is 323."), ChatEvent("done")]])
    llm.model = "nvidia/Qwen3.8-27B-NVFP4"
    app.state.llm = llm
    app.state.running_model = llm.model
    app.state.embedder = RecordingEmbedder()
    return client, app


def test_admin_chat_streams_the_running_model(db):
    client, app = _client()
    assert client.post("/admin/login", json={"email": "admin@janus-soft.com", "password": "correct-horse"}).status_code == 200
    info = client.get("/admin/chat")
    assert info.status_code == 200
    assert info.json()["model"] == "nvidia/Qwen3.8-27B-NVFP4"

    response = client.post("/admin/chat", json={"messages": [{"role": "user", "content": "What is 17 times 19?"}]})
    assert response.status_code == 200
    assert "17 times 19 is 323." in response.text
    sent = app.state.llm.chats[0]
    assert sent["tools"] == []
    assert sent["messages"][0]["role"] == "system"
    assert sent["messages"][-1] == {"role": "user", "content": "What is 17 times 19?"}

    empty = client.post("/admin/chat", json={"messages": [{"role": "assistant", "content": "Hello"}]})
    assert empty.status_code == 422


def test_vllm_answers_are_not_hidden_in_thinking():
    vllm = OpenAICompatClient("http://127.0.0.1:18765/v1", "nvidia/Qwen3.8-27B-NVFP4", reasoning_effort="")
    payload = vllm._base_payload(0.2)
    assert payload["chat_template_kwargs"] == {"enable_thinking": False}
    assert "reasoning_effort" not in payload

    ollama = OpenAICompatClient("http://127.0.0.1:11434/v1", "qwen3.6:latest", reasoning_effort="none")
    ollama_payload = ollama._base_payload(0.2)
    assert ollama_payload["reasoning_effort"] == "none"
    assert "chat_template_kwargs" not in ollama_payload
