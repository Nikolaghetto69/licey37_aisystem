# app/ai_service.py
import requests, uuid, urllib3, os
from dotenv import load_dotenv

load_dotenv()
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
GIGACHAT_AUTH_KEY = os.getenv("GIGACHAT_AUTH_KEY")

def get_token():
    url = "https://ngw.devices.sberbank.ru:9443/api/v2/oauth"
    headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json", "RqUID": str(uuid.uuid4()), "Authorization": f"Basic {GIGACHAT_AUTH_KEY}"}
    res = requests.post(url, headers=headers, data={"scope": "GIGACHAT_API_PERS"}, verify=False)
    return res.json()["access_token"]

async def ask_ai(system_prompt, user_prompt):
    try:
        token = get_token()
        url = "https://gigachat.devices.sberbank.ru/api/v1/chat/completions"
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
        payload = {"model": "GigaChat", "messages": [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}], "temperature": 0.3, "max_tokens": 1000}
        res = requests.post(url, headers=headers, json=payload, verify=False)
        return res.json()["choices"][0]["message"]["content"].strip()
    except Exception as e:
        return f"Ошибка ИИ: {e}"