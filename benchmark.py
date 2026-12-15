import asyncio
import time
import tracemalloc
from app.ai_service import ask_ai, ask_ai_batch

PROMPTS = [
    "Составь тест по теме Present Simple",
    "Составь тест по теме Past Simple",
    "Составь тест по теме Present Perfect",
    "Составь тест по теме Conditionals",
    "Составь тест по теме Passive Voice",
]


async def run():
    print("=== Бенчмарк (ПОСЛЕ оптимизации) ===")
    tracemalloc.start()

    start = time.time()
    for p in PROMPTS:
        await ask_ai("Ты — учитель английского.", p)
    seq_time = time.time() - start
    print(f"Последовательный: {seq_time:.2f} сек")

    start = time.time()
    await ask_ai_batch([("Ты — учитель английского.", p) for p in PROMPTS])
    batch_time = time.time() - start
    print(f"Batching: {batch_time:.2f} сек")
    print(f"Ускорение: {seq_time / batch_time:.1f}x")

    current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    print(f"Пиковое потребление памяти: {peak / 1024 / 1024:.2f} МБ")


if __name__ == "__main__":
    asyncio.run(run())
