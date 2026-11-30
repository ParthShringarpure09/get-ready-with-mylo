"""POST /assistant/chat: one turn of the wardrobe assistant."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator

from mylo_api.assistant import service
from mylo_api.assistant.model import AssistantModel, OpenAIAssistantModel
from mylo_api.auth.deps import Auth, DbSession
from mylo_api.config import get_settings
from mylo_api.core.errors import ApiError
from mylo_api.intelligence.embeddings import TextEmbedder
from mylo_api.search.routes import text_embedder_dep
from mylo_api.wardrobe.schemas import ItemOut

router = APIRouter(tags=["assistant"])


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)
    # Garments shown with an earlier assistant reply (for follow-up questions).
    garment_ids: list[str] = Field(default_factory=list, max_length=8)


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: list[Message] = Field(min_length=1, max_length=20)

    @field_validator("messages")
    @classmethod
    def _ends_with_user(cls, v: list[Message]) -> list[Message]:
        if v[-1].role != "user":
            raise ValueError("the last message must be the user's")
        return v


class ChatOut(BaseModel):
    reply: str
    garments: list[ItemOut]
    # Garments waiting for the user's Remove / Keep (nothing is deleted yet).
    pending_removal: list[ItemOut]
    # A tool changed the wardrobe (e.g. a new colour): screens should refresh.
    wardrobe_changed: bool
    model: str


def assistant_model_dep() -> AssistantModel:
    s = get_settings()
    if not s.openai_api_key:
        raise ApiError(503, "assistant_unavailable", "The assistant isn't set up on this server.")
    return OpenAIAssistantModel(s.openai_api_key, s.openai_chat_model or s.openai_vision_model)


@router.post("/assistant/chat", response_model=ChatOut)
def chat(
    body: ChatIn,
    auth: Auth,
    db: DbSession,
    model: Annotated[AssistantModel, Depends(assistant_model_dep)],
    embedder: Annotated[TextEmbedder | None, Depends(text_embedder_dep)],
) -> Any:
    """Ask about your wardrobe ("do I have a black T-shirt?"). Send the recent
    conversation (up to 20 messages, last one yours); nothing is stored."""
    turn = service.chat(db, auth.user.id, body.messages, model, embedder)
    return ChatOut(
        reply=turn.reply,
        garments=[ItemOut.model_validate(i) for i in turn.garments],
        pending_removal=[ItemOut.model_validate(i) for i in turn.pending_removal],
        wardrobe_changed=turn.wardrobe_changed,
        model=turn.model,
    )
