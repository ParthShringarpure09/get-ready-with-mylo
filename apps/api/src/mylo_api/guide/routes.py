"""POST /guide/chat: the homepage guide, about Mylo itself (two modes)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

from mylo_api.auth.deps import Auth, DbSession
from mylo_api.config import get_settings
from mylo_api.core.errors import ApiError
from mylo_api.guide import service
from mylo_api.guide.model import GuideModel, OpenAIGuideModel

router = APIRouter(tags=["guide"])


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    # Guide answers can be longer than wardrobe replies (technical questions).
    content: str = Field(min_length=1, max_length=4000)


class GuideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["home", "project"]
    messages: list[Message] = Field(min_length=1, max_length=20)

    @field_validator("messages")
    @classmethod
    def _ends_with_user(cls, v: list[Message]) -> list[Message]:
        if v[-1].role != "user":
            raise ValueError("the last message must be the user's")
        if len(v[-1].content) > 1000:
            raise ValueError("questions are limited to 1000 characters")
        return v


class GuideOut(BaseModel):
    reply: str
    suggestions: list[str]
    mode: Literal["home", "project"]
    model: str


def guide_model_dep() -> GuideModel:
    s = get_settings()
    if not s.openai_api_key:
        raise ApiError(503, "guide_unavailable", "Mylo's guide isn't set up on this server.")
    model = s.openai_guide_model or s.openai_chat_model or s.openai_vision_model
    return OpenAIGuideModel(s.openai_api_key, model)


@router.post("/guide/chat", response_model=GuideOut)
def chat(
    body: GuideIn,
    auth: Auth,
    db: DbSession,
    model: Annotated[GuideModel, Depends(guide_model_dep)],
) -> Any:
    """Ask about Mylo: `home` explains the platform, `project` explains how it
    was built. No wardrobe access; nothing is stored."""
    history = [{"role": m.role, "content": m.content} for m in body.messages]
    out = service.chat(db, auth.user.id, body.mode, history, model)
    return GuideOut(reply=out.reply, suggestions=out.suggestions, mode=body.mode, model=out.model)
