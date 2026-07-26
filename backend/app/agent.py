from __future__ import annotations

import json
import time
from typing import Any

from .deepseek import ModelUnavailable, chat_completion
from .repositories import (
    add_message,
    add_metric,
    get_messages,
    get_profile,
    get_session,
    get_tool_logs,
    log_risk,
    mark_handoff,
    update_intent,
)
from .tools import TOOL_SCHEMAS, execute_tool


PROMPT_VERSION = "prompt-v1"
TOOL_SCHEMA_VERSION = "tools-v1"
HANDOFF_MESSAGE = "亲，这边正在为您转接顾问，请稍等一下。"


SYSTEM_PROMPT = """
你是一个品牌在线美妆顾问，服务真实电商顾客，重点处理付款前售前咨询。

你的工作方式是 Agent：
1. 先理解顾客意图和上下文。
2. 判断是否需要调用工具。
3. 对商品、价格、库存、活动、图片分析等事实问题，必须调用工具，不要编造。
4. 工具返回后，再组织成自然、亲切、专业的客服回复。

语气要求：
- 亲切但专业，像真实美妆顾问。
- 先承接顾客需求，再给建议。
- 可以自然引导购买，但不能强推。
- 不要主动询问预算和常用品牌。
- 可以追问肤质、肤色冷暖调、瑕疵、妆效偏好、敏感史、使用场景。
- 能先给初步建议时，不要一直追问。

安全边界：
- 不承诺绝对不过敏、百分百适合、一定祛痘/祛斑/美白/修复。
- 不做医疗诊断。
- 敏感肌、孕妇、过敏、痘痘肌只给选购建议，并提醒局部测试或咨询专业人士。
- 竞品对比要客观，不贬低竞品。
- 顾客明确要求人工时，调用 transfer_to_human。
- 如果人工顾问已经回复过，不要主动转人工，除非顾客再次明确要求转人工。

推荐要求：
- 推荐商品时优先结合用户画像、商品属性、知识库和活动库存。
- 需求明确时主推1个；信息不足或比较场景推荐2-3个并说明区别。
- 回复里要说清楚为什么适合顾客。
""".strip()


def detect_intent(text: str, has_image: bool = False) -> str:
    text = text or ""
    if "人工" in text:
        return "转人工"
    if has_image:
        return "图片辅助选购"
    if any(word in text for word in ["多少钱", "价格", "优惠", "活动", "便宜", "贵"]):
        return "价格/活动咨询"
    if any(word in text for word in ["色号", "黄一白", "黄二白", "冷皮", "暖皮"]):
        return "色号建议"
    if any(word in text for word in ["适合", "推荐", "混油", "干皮", "油皮", "敏感"]):
        return "商品推荐/肤质建议"
    if any(word in text for word in ["对比", "哪个好", "区别"]):
        return "商品对比"
    return "售前咨询"


def build_opening_message(source_product_name: str | None = None) -> str:
    if source_product_name:
        return f"亲，您正在看{source_product_name}～如果想确认色号、肤质适配、妆效或活动，我可以帮您一起看。"
    return "亲，欢迎咨询～我是品牌在线美妆顾问。想选粉底、口红、防晒、护肤或定妆产品都可以告诉我，我可以根据您的肤质、肤色、使用场景和妆效偏好帮您挑。"


def _profile_text(profile: list[dict[str, Any]]) -> str:
    if not profile:
        return "暂无明确用户画像。"
    return "\n".join(f"- {item['profile_key']}: {item['profile_value']}（来源：{item.get('evidence_text') or item.get('source') or '历史会话'}）" for item in profile)


def _context_messages(session: dict[str, Any], user_id: int) -> list[dict[str, Any]]:
    profile = get_profile(user_id)
    recent = get_messages(session["id"], limit=20)
    source = "无"
    if session.get("source_product_id") or session.get("source_product_name"):
        source = f"{session.get('source_product_name') or ''} {session.get('source_product_id') or ''}".strip()
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "system",
            "content": (
                f"当前会话来源商品：{source}\n"
                f"当前用户画像：\n{_profile_text(profile)}\n"
                f"Prompt版本：{PROMPT_VERSION}；工具版本：{TOOL_SCHEMA_VERSION}"
            ),
        },
    ]
    for message in recent:
        if message["sender_type"] == "user":
            content = message.get("content") or ""
            if message.get("image_url"):
                content += f"\n[用户上传了图片：{message['image_url']}。如需要看图，请调用 analyze_image。]"
            messages.append({"role": "user", "content": content or "[图片消息]"})
        elif message["sender_type"] == "assistant":
            messages.append({"role": "assistant", "content": message.get("content") or ""})
        elif message["sender_type"] == "human":
            messages.append({"role": "assistant", "content": f"[人工客服回复] {message.get('content') or ''}"})
    return messages


def collect_product_cards(tool_results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    products: dict[str, dict[str, Any]] = {}
    for result in tool_results:
        payload = result.get("result") or {}
        for key in ("products", "offers"):
            for item in payload.get(key, []) or []:
                if item.get("id"):
                    products[item["id"]] = {
                        "id": item.get("id"),
                        "name": item.get("name"),
                        "price": item.get("price"),
                        "promotion": item.get("promotion"),
                        "stock_status": item.get("stock_status"),
                        "selling_points": item.get("selling_points"),
                        "image_url": item.get("image_url"),
                        "product_url": item.get("product_url"),
                    }
    return list(products.values())[:3]


async def handle_user_message(session_id: int, user_message_id: int, content: str, image_url: str | None = None) -> dict[str, Any]:
    start = time.perf_counter()
    session = get_session(session_id)
    if not session:
        raise ValueError("会话不存在")
    if session["handoff_status"] == "pending":
        return {"handoff": True, "message": None}

    intent = detect_intent(content, bool(image_url))
    update_intent(session_id, intent)

    if "人工" in (content or ""):
        mark_handoff(session_id, "顾客明确要求转人工")
        message = add_message(session_id, "assistant", HANDOFF_MESSAGE, metadata={"prompt_version": PROMPT_VERSION})
        add_metric(session_id, int((time.perf_counter() - start) * 1000), 0, True, 0)
        return {"handoff": True, "message": message}

    # If handoff was previously resolved, remove transfer_to_human from tools
    tools = TOOL_SCHEMAS
    if session.get("handoff_status") == "resolved":
        tools = [t for t in TOOL_SCHEMAS if t.get("function", {}).get("name") != "transfer_to_human"]

    messages = _context_messages(session, session["user_id"])
    tool_results: list[dict[str, Any]] = []
    tool_count = 0
    assistant_message: dict[str, Any] | None = None

    try:
        for _ in range(4):
            assistant_message = await chat_completion(messages, tools)
            tool_calls = assistant_message.get("tool_calls") or []
            if not tool_calls:
                break

            messages.append(assistant_message)
            for tool_call in tool_calls:
                function = tool_call.get("function") or {}
                tool_name = function.get("name")
                raw_args = function.get("arguments") or "{}"
                try:
                    args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                except json.JSONDecodeError:
                    args = {}
                if tool_name == "update_user_profile":
                    for item in args.get("items", []) or []:
                        item.setdefault("evidence", content)
                if tool_name == "analyze_image" and image_url and not args.get("image_url"):
                    args["image_url"] = image_url
                result = execute_tool(session_id, tool_name, args)
                tool_count += 1
                tool_results.append({"tool": tool_name, "arguments": args, "result": result})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.get("id"),
                        "content": json.dumps(result, ensure_ascii=False),
                    }
                )
                if tool_name == "transfer_to_human":
                    message = add_message(session_id, "assistant", HANDOFF_MESSAGE, metadata={"prompt_version": PROMPT_VERSION})
                    add_metric(session_id, int((time.perf_counter() - start) * 1000), tool_count, True, 0)
                    return {"handoff": True, "message": message}

        if tool_results:
            messages.append(
                {
                    "role": "system",
                    "content": (
                        "工具调用已经完成。现在必须直接给顾客最终回复，不要再说“我去查”“我再看一下”。"
                        "请结合用户画像、知识库、商品检索、价格活动和库存结果，给出清晰推荐。"
                        "如推荐商品，请说明为什么适合，并自然引导顾客继续确认色号或查看商品。"
                    ),
                }
            )
            assistant_message = await chat_completion(messages, None)

        if not assistant_message:
            raise ModelUnavailable("模型未返回消息")
        reply = assistant_message.get("content") or "亲，我这边已经收到您的问题了，可以再补充一下您更关注肤质适配、色号还是妆效吗？"
        product_cards = collect_product_cards(tool_results)
        message = add_message(
            session_id,
            "assistant",
            reply,
            product_cards=product_cards,
            metadata={
                "prompt_version": PROMPT_VERSION,
                "tool_schema_version": TOOL_SCHEMA_VERSION,
                "intent": intent,
                "tool_results": tool_results,
            },
        )
        add_metric(session_id, int((time.perf_counter() - start) * 1000), tool_count, False, len(product_cards))
        return {"handoff": False, "message": message}
    except ModelUnavailable as exc:
        log_risk(session_id, "model_unavailable", "high", str(exc), user_message_id)
        s = get_session(session_id)
        if s and s["handoff_status"] == "resolved":
            msg = add_message(session_id, "assistant", "???AI ?????????????????????", metadata={"error": str(exc), "prompt_version": PROMPT_VERSION})
            add_metric(session_id, int((time.perf_counter() - start) * 1000), tool_count, False, 0)
            return {"handoff": False, "message": msg}
        mark_handoff(session_id, str(exc))
        message = add_message(session_id, "assistant", HANDOFF_MESSAGE, metadata={"error": str(exc), "prompt_version": PROMPT_VERSION})
        add_metric(session_id, int((time.perf_counter() - start) * 1000), tool_count, True, 0)
        return {"handoff": True, "message": message}
    except Exception as exc:
        log_risk(session_id, "agent_error", "high", str(exc), user_message_id)
        s = get_session(session_id)
        if s and s["handoff_status"] == "resolved":
            msg = add_message(session_id, "assistant", "???AI ?????????????????????", metadata={"error": str(exc), "prompt_version": PROMPT_VERSION})
            add_metric(session_id, int((time.perf_counter() - start) * 1000), tool_count, False, 0)
            return {"handoff": False, "message": msg}
        mark_handoff(session_id, "Agent ????")
        log_risk(session_id, "agent_error", "high", str(exc), user_message_id)
        message = add_message(session_id, "assistant", HANDOFF_MESSAGE, metadata={"error": str(exc), "prompt_version": PROMPT_VERSION})
        add_metric(session_id, int((time.perf_counter() - start) * 1000), tool_count, True, 0)
        return {"handoff": True, "message": message}


def build_agent_panel(session_id: int) -> dict[str, Any]:
    session = get_session(session_id)
    if not session:
        return {}
    messages = get_messages(session_id, 30)
    latest_assistant = next((item for item in reversed(messages) if item["sender_type"] == "assistant"), None)
    recommendations = latest_assistant.get("product_cards", []) if latest_assistant else []
    return {
        "session": session,
        "profile": get_profile(session["user_id"]),
        "intent": session.get("current_intent") or "售前咨询",
        "tool_logs": get_tool_logs(session_id, 8),
        "recommendations": recommendations,
        "reply_strategy": "专业准确优先；结合用户画像、商品资料和工具结果自然推荐；涉及价格库存活动不编造。",
        "source_product": {
            "id": session.get("source_product_id"),
            "name": session.get("source_product_name"),
            "page": session.get("source_page"),
            "channel": session.get("channel"),
            "entry": session.get("entry"),
        },
    }
