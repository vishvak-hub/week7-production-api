import asyncio

import httpx

from app.config import settings


async def llm_ping() -> bool:
    if not settings.llm_api_key:          # mock mode is always "ok"
        return True
    try:
        async with httpx.AsyncClient(timeout=3) as c:
            r = await c.get(f"{settings.llm_base_url}/models",
                            headers={"Authorization": f"Bearer {settings.llm_api_key}"})
        return r.status_code == 200
    except Exception:
        return False


async def ask_llm(question: str, context: str = "") -> str:
    if not settings.llm_api_key:
        await asyncio.sleep(0.3)
        return f"[mock-llm] You asked: {question}\nContext:\n{context}"
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.post(
            f"{settings.llm_base_url}/chat/completions",
            headers={"Authorization": f"Bearer {settings.llm_api_key}"},
            json={"model": settings.llm_model, "messages": [
                {"role": "system", "content": f"Answer using this context:\n{context}"},
                {"role": "user", "content": question}]},
        )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]
