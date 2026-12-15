import asyncio
from app.ai_service import ask_ai


async def run_experiments():
    system = "Ты — учитель английского."
    prompt = "Составь тест по теме Present Simple"

    for temp in [0.0, 0.3, 0.7, 1.0]:
        res = await ask_ai(system, prompt, temperature=temp, max_tokens=300)
        print(f"\n--- temperature={temp} ---")
        print(res[:200])

    for tokens in [200, 500, 1000]:
        res = await ask_ai(system, prompt, temperature=0.1, max_tokens=tokens)
        print(f"\n--- max_tokens={tokens} ---")
        print(f"Длина ответа: {len(res)} символов")


if __name__ == "__main__":
    asyncio.run(run_experiments())
