"""A free conversation with the one model the desk is running. Admins only.

This does not search jobs, candidates, or the knowledge base. The desk assistant
on Ctrl+J still does that work.
"""

from __future__ import annotations

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.admin.access import admin_only

router = APIRouter(prefix="/admin", tags=["chat"])
logger = logging.getLogger("talent")

SYSTEM = "You are a helpful assistant speaking with an administrator. Answer directly and completely."


class ChatMessage(BaseModel):
    role: str
    content: str = Field(default="", max_length=12000)


class ChatIn(BaseModel):
    messages: list[ChatMessage] = Field(min_length=1, max_length=32)


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.get("/chat")
def chat_info(request: Request, session: Session = Depends(admin_only("chat"))):
    del session
    llm = getattr(request.app.state, "llm", None)
    return {"model": getattr(llm, "model", "") or ""}


@router.post("/chat")
def chat(body: ChatIn, request: Request, session: Session = Depends(admin_only("chat"))):
    del session
    messages: list[dict] = [{"role": "system", "content": SYSTEM}]
    for message in body.messages:
        if message.role not in ("user", "assistant"):
            raise HTTPException(status_code=422, detail="Messages are from you or the model.")
        text = message.content.strip()
        if text:
            messages.append({"role": message.role, "content": text})
    if len(messages) < 2 or messages[-1]["role"] != "user":
        raise HTTPException(status_code=422, detail="Send a message.")
    llm = request.app.state.llm

    def stream():
        try:
            yield ": open\n\n"
            for event in llm.stream_chat(messages, [], temperature=0.4, max_tokens=1200):
                if event.kind == "text" and event.text:
                    yield _sse({"type": "token", "text": event.text})
            yield _sse({"type": "done", "model": getattr(llm, "model", "") or ""})
        except Exception:
            logger.exception("admin chat failed")
            yield _sse({"type": "error", "message": "The model did not answer. Try again."})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )
