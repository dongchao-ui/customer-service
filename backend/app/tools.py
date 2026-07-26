from __future__ import annotations

from typing import Any

from .database import db, row_to_dict, rows_to_dicts
from .repositories import get_session, log_tool, mark_handoff, upsert_profile


def _like_query(query: str) -> str:
    return f"%{query.strip()}%"


def search_products(session_id: int, arguments: dict[str, Any]) -> dict[str, Any]:
    query = (arguments.get("query") or "").strip()
    category = (arguments.get("category") or "").strip()
    limit = int(arguments.get("limit") or 5)
    params: list[Any] = []
    where: list[str] = []

    if category:
        where.append("p.category LIKE ?")
        params.append(_like_query(category))
    if query:
        where.append(
            """
            (
              p.name LIKE ? OR p.category LIKE ? OR p.suitable_skin_types LIKE ?
              OR p.suitable_skin_tones LIKE ? OR p.finish_or_effect LIKE ?
              OR p.ingredients LIKE ? OR p.selling_points LIKE ?
            )
            """
        )
        params.extend([_like_query(query)] * 7)

    sql = "SELECT p.* FROM products p"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY CASE p.stock_status WHEN 'in_stock' THEN 0 WHEN 'low_stock' THEN 1 ELSE 2 END, p.price ASC LIMIT ?"
    params.append(limit)

    with db() as conn:
        rows = conn.execute(sql, params).fetchall()
        if not rows and query:
            rows = conn.execute(
                """
                SELECT p.*
                FROM product_search_fts f
                JOIN products p ON p.id = f.product_id
                WHERE product_search_fts MATCH ?
                LIMIT ?
                """,
                (query, limit),
            ).fetchall()

    products = rows_to_dicts(rows)
    result = {"products": products, "count": len(products)}
    summary = f"检索到 {len(products)} 个候选商品"
    log_tool(session_id, "search_products", arguments, result, summary)
    return result


def search_knowledge(session_id: int, arguments: dict[str, Any]) -> dict[str, Any]:
    query = (arguments.get("query") or "").strip()
    limit = int(arguments.get("limit") or 5)
    with db() as conn:
        rows = []
        if query:
            try:
                rows = conn.execute(
                    """
                    SELECT rowid AS id, title, category, content
                    FROM knowledge_fts
                    WHERE knowledge_fts MATCH ?
                    LIMIT ?
                    """,
                    (query, limit),
                ).fetchall()
            except Exception:
                rows = []
        if not rows:
            rows = conn.execute(
                """
                SELECT id, title, category, content
                FROM knowledge_articles
                WHERE title LIKE ? OR category LIKE ? OR content LIKE ?
                LIMIT ?
                """,
                (_like_query(query), _like_query(query), _like_query(query), limit),
            ).fetchall()
    articles = rows_to_dicts(rows)
    result = {"articles": articles, "count": len(articles)}
    summary = f"知识库命中 {len(articles)} 条内容"
    log_tool(session_id, "search_knowledge", arguments, result, summary)
    return result


def get_product_offer(session_id: int, arguments: dict[str, Any]) -> dict[str, Any]:
    product_ids = arguments.get("product_ids") or []
    if isinstance(product_ids, str):
        product_ids = [product_ids]
    product_ids = [str(item) for item in product_ids if item]
    if not product_ids:
        return {"offers": [], "count": 0}

    placeholders = ",".join("?" for _ in product_ids)
    with db() as conn:
        rows = conn.execute(
            f"""
            SELECT id, name, price, stock_status, promotion, product_url, image_url, selling_points
            FROM products
            WHERE id IN ({placeholders})
            """,
            product_ids,
        ).fetchall()
    offers = rows_to_dicts(rows)
    result = {"offers": offers, "count": len(offers)}
    summary = f"查询 {len(offers)} 个商品的价格、库存和活动"
    log_tool(session_id, "get_product_offer", arguments, result, summary)
    return result


def analyze_image(session_id: int, arguments: dict[str, Any]) -> dict[str, Any]:
    image_url = arguments.get("image_url") or ""
    purpose = arguments.get("purpose") or arguments.get("question") or "美妆选购辅助"
    result = {
        "provider": "mock",
        "image_url": image_url,
        "purpose": purpose,
        "quality": "可参考",
        "confidence": 0.72,
        "analysis": {
            "skin_tone_depth": "偏白到自然",
            "undertone": "偏暖调",
            "skin_observations": ["轻微泛红", "局部暗沉"],
            "product_guess": "如为商品截图，需要接入真实视觉模型后进一步识别",
        },
        "safety_note": "图片分析受光线、滤镜、美颜和角度影响，仅用于美妆选购建议，不作为医疗诊断。",
    }
    log_tool(session_id, "analyze_image", arguments, result, "完成图片辅助分析，结果仅供选购参考")
    return result


def update_user_profile(session_id: int, arguments: dict[str, Any]) -> dict[str, Any]:
    session = get_session(session_id)
    if not session:
        return {"updated": []}
    items = arguments.get("items") or []
    if isinstance(items, dict):
        items = [items]
    updated = []
    for item in items:
        key = str(item.get("key") or "").strip()
        value = str(item.get("value") or "").strip()
        evidence = str(item.get("evidence") or "").strip()
        if key and value:
            updated.append(upsert_profile(session["user_id"], key, value, evidence))
    result = {"updated": updated, "count": len(updated)}
    log_tool(session_id, "update_user_profile", arguments, result, f"更新 {len(updated)} 条用户画像")
    return result


def transfer_to_human(session_id: int, arguments: dict[str, Any]) -> dict[str, Any]:
    reason = arguments.get("reason") or "顾客请求转人工"
    mark_handoff(session_id, reason)
    result = {"handoff_status": "pending", "reason": reason}
    log_tool(session_id, "transfer_to_human", arguments, result, "已创建转人工请求")
    return result


def execute_tool(session_id: int, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    registry = {
        "search_products": search_products,
        "search_knowledge": search_knowledge,
        "get_product_offer": get_product_offer,
        "analyze_image": analyze_image,
        "update_user_profile": update_user_profile,
        "transfer_to_human": transfer_to_human,
    }
    if name not in registry:
        result = {"error": f"未知工具: {name}"}
        log_tool(session_id, name, arguments, result, "工具不存在", "error")
        return result
    return registry[name](session_id, arguments)


TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_products",
            "description": "按顾客需求检索美妆商品库，适合商品推荐、成分/肤质/色号匹配。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "顾客需求关键词，如混油皮 黄二白 通勤 粉底"},
                    "category": {"type": "string", "description": "商品品类，如粉底、口红、防晒、精华、散粉"},
                    "limit": {"type": "integer", "description": "返回数量，默认5"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_knowledge",
            "description": "检索美妆售前 FAQ 和知识库，用于肤质、色号、防晒、敏感肌等通用知识。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "limit": {"type": "integer"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_product_offer",
            "description": "查询商品当前价格、库存、活动和链接。涉及价格、优惠、库存时必须调用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "product_ids": {"type": "array", "items": {"type": "string"}},
                },
                "required": ["product_ids"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_image",
            "description": "分析顾客上传的自拍、手腕照或商品截图。结果仅用于美妆选购建议。",
            "parameters": {
                "type": "object",
                "properties": {
                    "image_url": {"type": "string"},
                    "purpose": {"type": "string"},
                },
                "required": ["image_url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_user_profile",
            "description": "把顾客本轮明确表达的肤质、肤色、敏感点、妆效偏好、使用场景等写入用户画像。",
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "key": {"type": "string"},
                                "value": {"type": "string"},
                                "evidence": {"type": "string"},
                            },
                            "required": ["key", "value", "evidence"],
                        },
                    }
                },
                "required": ["items"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "transfer_to_human",
            "description": "顾客明确要求人工，或关键模型/工具异常时转人工。",
            "parameters": {
                "type": "object",
                "properties": {"reason": {"type": "string"}},
                "required": ["reason"],
            },
        },
    },
]
