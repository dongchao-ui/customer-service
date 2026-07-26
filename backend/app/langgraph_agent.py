from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph

from .deepseek import ModelUnavailable, chat_completion
from .repositories import (
    add_message, add_metric, get_messages, get_profile,
    get_session, get_tool_logs, log_risk, mark_handoff, update_intent,
)
from .tools import TOOL_SCHEMAS, execute_tool


PROMPT_VERSION = "prompt-v1"
TOOL_SCHEMA_VERSION = "tools-v1"
HANDOFF_MSG = "\u4eb2\uff0c\u8fd9\u8fb9\u6b63\u5728\u4e3a\u60a8\u8f6c\u63a5\u987e\u95ee\uff0c\u8bf7\u7a0d\u7b49\u4e00\u4e0b\u3002"

_SYSTEM_PROMPT = """\u4f60\u662f\u4e00\u4e2a\u54c1\u724c\u5728\u7ebf\u7f8e\u5986\u987e\u95ee\u3002
1. \u5148\u7406\u89e3\u987e\u5ba2\u610f\u56fe\u548c\u4e0a\u4e0b\u6587\u3002
2. \u5224\u65ad\u662f\u5426\u9700\u8981\u8c03\u7528\u5de5\u5177\u3002
3. \u5bf9\u5546\u54c1\u3001\u4ef7\u683c\u3001\u5e93\u5b58\u3001\u6d3b\u52a8\u3001\u56fe\u7247\u5206\u6790\u7b49\u4e8b\u5b9e\u95ee\u9898\uff0c\u5fc5\u987b\u8c03\u7528\u5de5\u5177\uff0c\u4e0d\u8981\u7f16\u9020\u3002
4. \u5de5\u5177\u8fd4\u56de\u540e\uff0c\u518d\u7ec4\u7ec7\u6210\u81ea\u7136\u3001\u4eb2\u5207\u3001\u4e13\u4e1a\u7684\u5ba2\u670d\u56de\u590d\u3002

\u8bed\u6c14\u8981\u6c42\uff1a
- \u4eb2\u5207\u4f46\u4e13\u4e1a\uff0c\u50cf\u771f\u5b9e\u7f8e\u5986\u987e\u95ee\u3002
- \u5148\u627f\u63a5\u987e\u5ba2\u9700\u6c42\uff0c\u518d\u7ed9\u5efa\u8bae\u3002
- \u53ef\u4ee5\u81ea\u7136\u5f15\u5bfc\u8d2d\u4e70\uff0c\u4f46\u4e0d\u80fd\u5f3a\u63a8\u3002
- \u4e0d\u8981\u4e3b\u52a8\u8be2\u95ee\u9884\u7b97\u548c\u5e38\u7528\u54c1\u724c\u3002
- \u80fd\u5148\u7ed9\u521d\u6b65\u5efa\u8bae\u65f6\uff0c\u4e0d\u8981\u4e00\u76f4\u8ffd\u95ee\u3002

\u5b89\u5168\u8fb9\u754c\uff1a
- \u4e0d\u627f\u8bba\u7edd\u5bf9\u4e0d\u8fc7\u654f\u3001\u767e\u5206\u767e\u9002\u5408\u3002
- \u4e0d\u505a\u533b\u7597\u8bca\u65ad\u3002
- \u654f\u611f\u808c\u3001\u5b55\u5987\u3001\u8fc7\u654f\u3001\u75d8\u75d8\u808c\u53ea\u7ed9\u9009\u8d2d\u5efa\u8bae\u3002
- \u7ade\u54c1\u5bf9\u6bd4\u8981\u5ba2\u89c2\uff0c\u4e0d\u8d2c\u4f4e\u7ade\u54c1\u3002
- \u5982\u679c\u4eba\u5de5\u987e\u95ee\u5df2\u7ecf\u56de\u590d\u8fc7\uff0c\u4e0d\u8981\u4e3b\u52a8\u8f6c\u4eba\u5de5\uff0c\u9664\u975e\u987e\u5ba2\u518d\u6b21\u660e\u786e\u8981\u6c42\u8f6c\u4eba\u5de5\u3002

\u63a8\u8350\u8981\u6c42\uff1a
- \u63a8\u8350\u5546\u54c1\u65f6\u4f18\u5148\u7ed3\u5408\u7528\u6237\u753b\u50cf\u3001\u5546\u54c1\u5c5e\u6027\u3001\u77e5\u8bc6\u5e93\u548c\u6d3b\u52a8\u5e93\u5b58\u3002
- \u9700\u6c42\u660e\u786e\u65f6\u4e3b\u63a81\u4e2a\uff1b\u4fe1\u606f\u4e0d\u8db3\u6216\u6bd4\u8f83\u573a\u666f\u63a8\u83502-3\u4e2a\u5e76\u8bf4\u660e\u533a\u522b\u3002
- \u56de\u590d\u91cc\u8981\u8bf4\u660e\u4e3a\u4ec0\u4e48\u9002\u5408\u987e\u5ba2\u3002
"""


class AgentState(TypedDict):
    messages: list[dict[str, Any]]
    session_id: int
    user_id: int
    intent: str
    tool_results: list[dict[str, Any]]
    product_cards: list[dict[str, Any]]
    handoff: bool
    handoff_reason: str
    final_response: dict[str, Any] | None
    start_time: float
    user_message_id: int


def _load_context(state: AgentState) -> AgentState:
    session = get_session(state["session_id"])
    profile = get_profile(session["user_id"])
    recent = get_messages(state["session_id"], limit=20)
    profile_text = "\u6682\u65e0\u7528\u6237\u753b\u50cf\u3002"
    if profile:
        profile_text = "\n".join(
            f"- {item['profile_key']}: {item['profile_value']} (\u6765\u6e90: {item.get('evidence_text') or item.get('source') or '\u5386\u53f2\u4f1a\u8bdd'})"
            for item in profile
        )
    source = "\u65e0"
    if session.get("source_product_id") or session.get("source_product_name"):
        source = f"{session.get('source_product_name') or ''} {session.get('source_product_id') or ''}".strip()
    conv = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "system", "content": f"\u6765\u6e90\u5546\u54c1: {source}\n\u7528\u6237\u753b\u50cf:\n{profile_text}"},
    ]
    for msg in recent:
        if msg["sender_type"] in ("user", "assistant"):
            c = msg.get("content") or ""
            if msg.get("image_url") and msg["sender_type"] == "user":
                c += f"\n[\u56fe\u7247: {msg['image_url']}]"
            conv.append({"role": msg["sender_type"], "content": c or "[\u56fe\u7247\u6d88\u606f]"})
        elif msg["sender_type"] == "human":
            conv.append({"role": "assistant", "content": f"[\u4eba\u5de5\u56de\u590d] {msg.get('content') or ''}"})
    state["messages"] = conv
    state["user_id"] = session["user_id"]
    return state


async def _call_model(state: AgentState) -> AgentState:
    try:
        # If handoff was previously resolved, remove transfer_to_human from tools
        tools = TOOL_SCHEMAS
        if state.get("handoff_reason") or state.get("handoff"):
            pass
        elif any(m.get("role") == "assistant" and "[????]" in (m.get("content") or "") for m in state.get("messages", [])):
            tools = [t for t in TOOL_SCHEMAS if t.get("function", {}).get("name") != "transfer_to_human"]
        response = await chat_completion(state["messages"], tools)
        state["messages"].append(response)
        for tc in (response.get("tool_calls") or []):
            if tc.get("function", {}).get("name") == "transfer_to_human":
                reason = json.loads(tc["function"]["arguments"]).get("reason", "\u987e\u5ba2\u8f6c\u4eba\u5de5")
                state["handoff"] = True
                state["handoff_reason"] = reason
                mark_handoff(state["session_id"], reason)
                return state
        return state
    except ModelUnavailable as exc:
        log_risk(session_id, "model_unavailable", "high", str(exc), user_message_id)
        current = get_session(session_id)
        if current and current["handoff_status"] == "resolved":
            msg = add_message(session_id, "assistant", "???AI ?????????????????????", metadata={"error": str(exc), "prompt_version": PROMPT_VERSION})
            add_metric(session_id, int((time.perf_counter() - start) * 1000), 0, False, 0)
            return {"handoff": False, "message": msg}
        mark_handoff(session_id, str(exc))
        log_risk(session_id, "model_unavailable", "high", str(exc), user_message_id)
        return {"handoff": True, "message": add_message(session_id, "assistant", HANDOFF_MSG, metadata={"error": str(exc), "prompt_version": PROMPT_VERSION})}
    except Exception as exc:
        log_risk(session_id, "agent_error", "high", str(exc), user_message_id)
        current = get_session(session_id)
        if current and current["handoff_status"] == "resolved":
            msg = add_message(session_id, "assistant", "???AI ?????????????????????", metadata={"error": str(exc), "prompt_version": PROMPT_VERSION})
            add_metric(session_id, int((time.perf_counter() - start) * 1000), 0, False, 0)
            return {"handoff": False, "message": msg}
        mark_handoff(session_id, "LangGraph: " + str(exc))
        log_risk(session_id, "agent_error", "high", str(exc), user_message_id)
        return {"handoff": True, "message": add_message(session_id, "assistant", HANDOFF_MSG, metadata={"error": str(exc), "prompt_version": PROMPT_VERSION})}
