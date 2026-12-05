"""
Phase 5 Automated Tests — Requirement D (Complete Human Support Handoff).

Verifies end-to-end:
1. When a customer asks for a human/person in chat, the chat is automatically routed
   to the support queue (`support_tickets`) with a short auto-generated `conversation_summary`.
2. When the AI indicates it cannot help/resolve an issue, the backend safety net
   automatically escalates it (`escalated_reason='AI_UNRESOLVED'`) with a chat summary.
3. The support person opens the ticket (`GET /api/admin/support-tickets/{id}`), sees
   the short summary + full PII-masked conversation history, and replies from the
   dashboard (`POST /api/admin/support-tickets/{id}/reply`).
4. The customer receives the `HUMAN_AGENT` reply live via `GET /api/chat/sessions/{id}/messages`
   and `GET /api/chat/sessions/latest`.
5. Strict authorization & data isolation: Customer B cannot read Customer A's chat
   session (HTTP 403), and customers cannot call admin reply endpoints (HTTP 403).
"""

from __future__ import annotations

import secrets

from fastapi.testclient import TestClient
from sqlalchemy import delete

from backend.app.database import create_session
from backend.app.main import app
from backend.app.models import (
    AuthSession,
    ChatLog,
    ChatMessage,
    ChatSession,
    Customer,
    EmailNotification,
    SupportTicket,
)
from backend.app.services.agent_service import (
    ConversationMemoryStore,
    LLMTurnResult,
    ShoppingAgentService,
)
from backend.app.tools.shopping_tools import ToolContext
from tests.auth_helpers import temporary_admin_headers

client = TestClient(app)


class _StubLLM:
    """Deterministic LLM stub returning scripted replies without burning Gemini quota."""

    def __init__(self, replies: list[str]) -> None:
        self._replies = list(replies)

    def generate(self, *, contents, system_instruction, tools) -> LLMTurnResult:
        reply = self._replies.pop(0) if self._replies else "How else can I help?"
        return LLMTurnResult(text=reply, tool_calls=[])


def _register_temp_customer(name: str, email: str) -> tuple[int, dict[str, str]]:
    resp = client.post(
        "/api/auth/customer/register",
        json={
            "name": name,
            "email": email,
            "phone": "9876543210",
            "password": "StrongPassword123!",
            "confirm_password": "StrongPassword123!",
            "delivery_address": "42 Residency Road, Bengaluru",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["user"]["customer_id"], {"Authorization": f"Bearer {data['access_token']}"}


def test_complete_human_handoff_summary_dashboard_reply_and_customer_receipt() -> None:
    """Full Requirement D flow: customer asks for human -> summary -> admin replies -> customer sees reply."""
    suffix = secrets.token_hex(4)
    cust_a_id, headers_a = _register_temp_customer("Kavya Nair", f"phase5_a_{suffix}@example.com")
    cust_b_id, headers_b = _register_temp_customer("Dev Sharma", f"phase5_b_{suffix}@example.com")
    created_sessions: list[str] = []

    try:
        # 1. Customer A chats about an issue (including PII phone/email) and asks for a human person
        stub_agent = ShoppingAgentService(
            llm_client=_StubLLM(
                [
                    "I understand your package for Order #77 arrived torn. Let me know how you'd like to proceed.",
                    "Sure, I will connect you right away.",
                ]
            ),
            store=ConversationMemoryStore(),
        )
        with create_session() as db:
            ctx = ToolContext(db=db, customer_id=cust_a_id)
            turn1 = stub_agent.handle_message(
                ctx,
                message="My Order #77 arrived damaged! My phone is 9876543210 and email is kavya@example.com.",
            )
            session_id = turn1.session_id
            created_sessions.append(session_id)
            assert turn1.escalated_to_human is False

            turn2 = stub_agent.handle_message(
                ctx,
                message="Can I please talk to a real human agent?",
                session_id=session_id,
            )
            assert turn2.escalated_to_human is True
            assert turn2.support_ticket is not None
            ticket_id = turn2.support_ticket["ticket_id"]
            assert turn2.support_ticket["escalated_reason"] == "CUSTOMER_REQUEST"
            summary = turn2.support_ticket["conversation_summary"] or ""
            assert "#77" in summary
            assert "9876543210" not in summary  # PII masked in summary!
            assert "kavya@example.com" not in summary

        # 2. Verify AI-unable-to-help auto-escalation too
        unable_agent = ShoppingAgentService(
            llm_client=_StubLLM(["I am unable to resolve this bank double-charge dispute on my own."]),
            store=ConversationMemoryStore(),
        )
        with create_session() as db:
            ctx = ToolContext(db=db, customer_id=cust_a_id)
            turn_unable = unable_agent.handle_message(
                ctx,
                message="My credit card was charged twice by my bank!",
            )
            created_sessions.append(turn_unable.session_id)
            assert turn_unable.escalated_to_human is True
            assert turn_unable.support_ticket is not None
            assert turn_unable.support_ticket["escalated_reason"] == "AI_UNRESOLVED"

        # 3. Customer cannot call Admin reply endpoint -> 403
        assert (
            client.post(
                f"/api/admin/support-tickets/{ticket_id}/reply",
                headers=headers_a,
                json={"message": "Fake agent reply"},
            ).status_code
            == 403
        )

        # 4. Admin opens ticket from Support Queue, inspects summary & history, and sends a live reply
        with temporary_admin_headers() as admin_headers:
            detail_resp = client.get(f"/api/admin/support-tickets/{ticket_id}", headers=admin_headers)
            assert detail_resp.status_code == 200, detail_resp.text
            detail = detail_resp.json()
            assert detail["ticket"]["ticket_id"] == ticket_id
            assert "#77" in (detail["ticket"]["conversation_summary"] or "")
            assert len(detail["messages"]) >= 4  # 2 customer + 2 AI messages
            # PII masked in admin chat history view
            all_admin_texts = " ".join(m["message_text"] for m in detail["messages"])
            assert "9876543210" not in all_admin_texts

            reply_text = "Hi Kavya! I've verified Order #77 and arranged a priority free replacement pickup."
            reply_resp = client.post(
                f"/api/admin/support-tickets/{ticket_id}/reply",
                headers=admin_headers,
                json={"message": reply_text, "resolve_ticket": False},
            )
            assert reply_resp.status_code == 200, reply_resp.text
            reply_data = reply_resp.json()
            assert reply_data["ticket"]["status"] == "IN_PROGRESS"
            assert reply_data["ticket"]["assigned_agent"] is not None
            assert reply_data["reply_message"]["sender_role"] == "HUMAN_AGENT"
            assert reply_data["reply_message"]["message_text"] == reply_text

            # 5. Customer A sees the live HUMAN_AGENT reply in their chat session!
            cust_msgs_resp = client.get(f"/api/chat/sessions/{session_id}/messages", headers=headers_a)
            assert cust_msgs_resp.status_code == 200, cust_msgs_resp.text
            cust_history = cust_msgs_resp.json()
            assert cust_history["active_ticket"]["ticket_id"] == ticket_id
            assert cust_history["active_ticket"]["status"] == "IN_PROGRESS"
            human_replies = [m for m in cust_history["messages"] if m["sender_role"] == "HUMAN_AGENT"]
            assert len(human_replies) == 1
            assert human_replies[0]["message_text"] == reply_text

            # 6. Customer B MUST NOT access Customer A's chat session -> 403
            stolen = client.get(f"/api/chat/sessions/{session_id}/messages", headers=headers_b)
            assert stolen.status_code == 403

            # 7. Admin sends final resolution reply with resolve_ticket=True
            resolve_resp = client.post(
                f"/api/admin/support-tickets/{ticket_id}/reply",
                headers=admin_headers,
                json={"message": "Your replacement shipment is dispatched. Closing this ticket now!", "resolve_ticket": True},
            )
            assert resolve_resp.status_code == 200
            assert resolve_resp.json()["ticket"]["status"] == "RESOLVED"
    finally:
        with create_session() as db:
            db.execute(delete(EmailNotification).where(EmailNotification.customer_id.in_([cust_a_id, cust_b_id])))
            db.execute(delete(ChatMessage).where(ChatMessage.customer_id.in_([cust_a_id, cust_b_id])))
            db.execute(delete(ChatLog).where(ChatLog.customer_id.in_([cust_a_id, cust_b_id])))
            db.execute(delete(SupportTicket).where(SupportTicket.customer_id.in_([cust_a_id, cust_b_id])))
            if created_sessions:
                db.execute(delete(ChatSession).where(ChatSession.session_id.in_(created_sessions)))
            db.execute(delete(AuthSession).where(AuthSession.user_id.in_([cust_a_id, cust_b_id])))
            db.execute(delete(Customer).where(Customer.customer_id.in_([cust_a_id, cust_b_id])))
            db.commit()
