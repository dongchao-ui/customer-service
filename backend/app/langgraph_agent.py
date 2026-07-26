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
        response = await chat_completion(state["messages"], TOOL_SCHEMAS)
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
        mark_handoff(state["session_id"], str(exc))
        log_risk(state["session_id"], "model_unavailable", "high", str(exc), state.get("user_message_id"))
        state["handoff"] = True
        state["handoff_reason"] = str(exc)
        return state


async def _execute_tools(state: AgentState) -> AgentState:
    last = state["messages"][-1]
    calls = last.get("tool_calls") or []
    if not calls:
        return state
    async def run(tc: dict) -> dict:
        fn = tc.get("function", {})
        name = fn.get("name", "")
        raw = fn.get("arguments", "{}")
        args = json.loads(raw) if isinstance(raw, str) else {}
        result = await asyncio.to_thread(execute_tool, state["session_id"], name, args)
        state["tool_results"].append({"tool": name, "result": result, "arguments": args})
        return {"role": "tool", "tool_call_id": tc.get("id", ""), "content": json.dumps(result, ensure_ascii=False)}
    state["messages"].extend(await asyncio.gather(*[run(tc) for tc in calls]))
    return state


def _should_continue(state: AgentState) -> Literal["tools", "handoff", "end"]:
    if state.get("handoff"):
        return "handoff"
    calls = state["messages"][-1].get("tool_calls") if state["messages"] else []
    if calls and any(tc.get("function", {}).get("name") == "transfer_to_human" for tc in calls):
        return "handoff"
    return "tools" if calls else "end"


def _finalize(state: AgentState) -> AgentState:
    elapsed = int((time.perf_counter() - state["start_time"]) * 1000)
    if state.get("handoff"):
        msg = add_message(state["session_id"], "assistant", HANDOFF_MSG, metadata={"error": state["handoff_reason"], "prompt_version": PROMPT_VERSION, "tool_schema_version": TOOL_SCHEMA_VERSION})
        add_metric(state["session_id"], elapsed, len(state["tool_results"]), True, 0)
        state["final_response"] = msg
        return state
    from .agent import collect_product_cards
    cards = collect_product_cards(state["tool_results"])
    reply = state["messages"][-1].get("content", "") if state["messages"] else ""
    msg = add_message(state["session_id"], "assistant", reply or HANDOFF_MSG, product_cards=cards, metadata={"prompt_version": PROMPT_VERSION, "tool_schema_version": TOOL_SCHEMA_VERSION, "intent": state.get("intent"), "tool_results": state["tool_results"]})
    update_intent(state["session_id"], state.get("intent", "\u552e\u524d\u54a8\u8be2"))
    add_metric(state["session_id"], elapsed, len(state["tool_results"]), False, len(cards))
    state["final_response"] = msg
    return state


def _detect_intent(text: str) -> str:
    t = text or ""
    if "\u4eba\u5de5" in t: return "\u8f6c\u4eba\u5de5"
    if any(w in t for w in ["\u591a\u5c11\u94b1","\u4ef7\u683c","\u4f18\u60e0","\u6d3b\u52a8","\u4fbf\u5b9c","\u8d35"]): return "\u4ef7\u683c/\u6d3b\u52a8\u54a8\u8be2"
    if any(w in t for w in ["\u6df7\u6cb9","\u5e72\u76ae","\u6cb9\u76ae","\u654f\u611f","\u9002\u5408","\u63a8\u8350"]): return "\u5546\u54c1\u63a8\u8350/\u80a4\u8d28\u5efa\u8bae"
    if any(w in t for w in ["\u8272\u53f7","\u9ec4\u4e00\u767d","\u9ec4\u4e8c\u767d"]): return "\u8272\u53f7\u5efa\u8bae"
    return "\u552e\u524d\u54a8\u8be2"


def build_opening_message(source_product_name: str | None = None) -> str:
    if source_product_name: return f"\u4eb2\uff0c\u60a8\u6b63\u5728\u770b{source_product_name}\uff5e"
    return "\u4eb2\uff0c\u6b22\u8fce\u54a8\u8be2\uff5e\u6211\u662f\u54c1\u724c\u5728\u7ebf\u7f8e\u5986\u987e\u95ee\u3002"


def build_agent_panel(session_id: int) -> dict[str, Any]:
    from .agent import build_agent_panel as _bp
    return _bp(session_id)


_graph_instance = None


def get_graph():
    global _graph_instance
    if _graph_instance is None:
        import sqlite3
        conn = sqlite3.connect("C:/beauty_agent_data/langgraph_checkpoints.sqlite", check_same_thread=False)
        cp = SqliteSaver(conn)
        b = StateGraph(AgentState)
        b.add_node("load_context", _load_context)
        b.add_node("call_model", _call_model)
        b.add_node("execute_tools", _execute_tools)
        b.add_node("finalize", _finalize)
        b.set_entry_point("load_context")
        b.add_edge("load_context", "call_model")
        b.add_conditional_edges("call_model", _should_continue, {"tools": "execute_tools", "handoff": "finalize", "end": "finalize"})
        b.add_edge("execute_tools", "call_model")
        b.set_finish_point("finalize")
        _graph_instance = b.compile(checkpointer=cp)
    return _graph_instance


async def handle_user_message(session_id: int, user_message_id: int, content: str, image_url: str | None = None) -> dict[str, Any]:
    import time
    start = time.perf_counter()
    session = get_session(session_id)
    if not session:
        raise ValueError("\u4f1a\u8bdd\u4e0d\u5b58\u5728")
    if session["handoff_status"] == "pending" and "\u4eba\u5de5" not in (content or ""):
        return {"handoff": True, "message": None}
    intent = _detect_intent(content)
    update_intent(session_id, intent)
    if "\u4eba\u5de5" in (content or ""):
        mark_handoff(session_id, "\u987e\u5ba2\u660e\u786e\u8981\u6c42\u8f6c\u4eba\u5de5")
        return {"handoff": True, "message": add_message(session_id, "assistant", HANDOFF_MSG, metadata={"prompt_version": PROMPT_VERSION})}
    initial: AgentState = {"messages": [], "session_id": session_id, "user_id": 0, "intent": intent, "tool_results": [], "product_cards": [], "handoff": False, "handoff_reason": "", "final_response": None, "start_time": start, "user_message_id": user_message_id}
    try:
        result = await get_graph().ainvoke(initial, {"configurable": {"thread_id": str(session_id)}})
        return {"handoff": result.get("handoff", False), "message": result.get("final_response")}
    except ModelUnavailable as exc:
        mark_handoff(session_id, str(exc))
        log_risk(session_id, "model_unavailable", "high", str(exc), user_message_id)
        return {"handoff": True, "message": add_message(session_id, "assistant", HANDOFF_MSG, metadata={"error": str(exc), "prompt_version": PROMPT_VERSION})}
    except Exception as exc:
        mark_handoff(session_id, f"LangGraph: {exc}")
        log_risk(session_id, "agent_error", "high", str(exc), user_message_id)
        return {"handoff": True, "message": add_message(session_id, "assistant", HANDOFF_MSG, metadata={"error": str(exc), "prompt_version": PROMPT_VERSION})}
