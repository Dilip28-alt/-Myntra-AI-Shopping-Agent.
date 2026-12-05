"""Conversational AI shopping chat & live human-support message API router."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.app.api.dependencies import get_tool_context
from backend.app.schemas.chat import ChatRequest, ChatResponse, ChatSessionHistoryOut
from backend.app.services.admin_service import get_customer_session_history
from backend.app.services.agent_service import conversation_store, default_agent_service
from backend.app.tools.shopping_tools import ToolContext

router = APIRouter(prefix="/api/chat", tags=["AI Shopping Agent"])


@router.post("", response_model=ChatResponse, summary="Send a natural-language message to the AI shopping assistant")
def chat_endpoint(
    payload: ChatRequest,
    ctx: ToolContext = Depends(get_tool_context),
) -> ChatResponse:
    return default_agent_service.handle_message(
        ctx,
        message=payload.message,
        session_id=payload.session_id,
    )


@router.get(
    "/sessions/latest",
    response_model=ChatSessionHistoryOut | None,
    summary="Restore the authenticated customer's latest persistent chat session and any human support replies",
)
def get_latest_chat_session(
    ctx: ToolContext = Depends(get_tool_context),
) -> ChatSessionHistoryOut | None:
    return get_customer_session_history(ctx.db, customer_id=ctx.customer_id)


@router.get(
    "/sessions/{session_id}/messages",
    response_model=ChatSessionHistoryOut,
    summary="Fetch all persistent messages (including live HUMAN_AGENT replies) for the customer's session",
)
def get_chat_session_messages(
    session_id: str,
    ctx: ToolContext = Depends(get_tool_context),
) -> ChatSessionHistoryOut:
    result = get_customer_session_history(
        ctx.db,
        customer_id=ctx.customer_id,
        session_id=session_id,
    )
    assert result is not None
    return result


@router.delete("/{session_id}", summary="Reset conversation memory for the authenticated customer")
def clear_chat_session(
    session_id: str,
    ctx: ToolContext = Depends(get_tool_context),
) -> dict[str, bool | str]:
    cleared = conversation_store.clear(ctx.customer_id, session_id)
    return {"session_id": session_id, "cleared": cleared}
