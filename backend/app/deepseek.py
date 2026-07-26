from __future__ import annotations

import os
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(os.path.dirname(__file__)), ".env"))


class ModelUnavailable(RuntimeError):
    pass


async def chat_completion(messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        raise ModelUnavailable("DEEPSEEK_API_KEY 未配置")

    base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
    model = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": 0.35,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    try:
        async with httpx.AsyncClient(timeout=35) as client:
            response = await client.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json=payload,
            )
    except httpx.TimeoutException as exc:
        raise ModelUnavailable("DeepSeek 调用超时") from exc
    except httpx.HTTPError as exc:
        raise ModelUnavailable(f"DeepSeek 网络异常: {exc}") from exc

    if response.status_code >= 400:
        raise ModelUnavailable(f"DeepSeek 返回错误: {response.status_code} {response.text[:200]}")

    data = response.json()
    if not data.get("choices"):
        raise ModelUnavailable("DeepSeek 返回为空")
    return data["choices"][0]["message"]
