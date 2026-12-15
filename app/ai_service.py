import os
import uuid
import asyncio
import httpx
import urllib3
from dotenv import load_dotenv

load_dotenv()
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

GIGACHAT_AUTH_KEY = os.getenv("GIGACHAT_AUTH_KEY")

_token_cache = {"token": None, "expires_at": 0}

DEFAULT_TEMPERATURE = 0.1
DEFAULT_MAX_TOKENS = 1000


async def get_token_async():
    now = asyncio.get_event_loop().time()
    if _token_cache["token"] and now < _token_cache["expires_at"]:
        return _token_cache["token"]

    auth_url = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "RqUID": str(uuid.uuid4()),
        "Authorization": f"Basic {GIGACHAT_AUTH_KEY}",
    }
    data = {"scope": "GIGACHAT_API_PERS"}

    async with httpx.AsyncClient(verify=False, timeout=30) as client:
        res = await client.post(auth_url, headers=headers, data=data)
        res.raise_for_status()
        result = res.json()
        _token_cache["token"] = result["access_token"]
        _token_cache["expires_at"] = now + 25 * 60
        return _token_cache["token"]


async def ask_ai(
    system_prompt: str,
    user_prompt: str,
    temperature: float = DEFAULT_TEMPERATURE,
    max_tokens: int = DEFAULT_MAX_TOKENS,
):
    try:
        token = await get_token_async()
        url = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {token}",
        }
        payload = {
            "model": "GigaChat",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        async with httpx.AsyncClient(verify=False, timeout=60) as client:
            res = await client.post(url, headers=headers, json=payload)
            res.raise_for_status()
            return res.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return f"Ошибка ИИ: {e}"


async def ask_ai_batch(requests_list, temperature: float = DEFAULT_TEMPERATURE, max_tokens: int = DEFAULT_MAX_TOKENS):
    tasks = [ask_ai(sys, usr, temperature=temperature, max_tokens=max_tokens) for sys, usr in requests_list]
    return await asyncio.gather(*tasks)
