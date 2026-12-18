import asyncio
import os
import sys
import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import quote

HEARTBEAT = Path("/tmp/bot-heartbeat")


def database_url():
    user = quote(os.environ["POSTGRES_USER"], safe="")
    password = quote(os.environ["POSTGRES_PASSWORD"], safe="")
    database = quote(os.environ["POSTGRES_DB"], safe="")
    host = os.environ["POSTGRES_HOST"]
    return f"postgresql://{user}:{password}@{host}:5432/{database}"


def live():
    try:
        return time.monotonic() - float(HEARTBEAT.read_text()) < 20
    except (OSError, ValueError):
        return False


async def ready():
    if not live():
        return False

    import asyncpg

    try:
        connection = await asyncpg.connect(database_url(), timeout=2)
        try:
            await connection.fetch("SELECT id FROM messages LIMIT 1", timeout=2)
        finally:
            await connection.close(timeout=0.5)
    except (asyncpg.PostgresError, OSError, TimeoutError):
        return False
    return True


async def beat():
    pending = HEARTBEAT.with_suffix(".tmp")
    while True:
        pending.write_text(str(time.monotonic()))
        pending.replace(HEARTBEAT)
        await asyncio.sleep(3)


async def init_database():
    import asyncpg
    import init_db

    for attempt in range(12):
        try:
            await asyncio.wait_for(init_db.main(), timeout=8)
            return
        except (OSError, TimeoutError, asyncpg.CannotConnectNowError):
            if attempt == 11:
                raise
            await asyncio.sleep(5)


def configure_model_provider():
    groq_key = os.getenv("GROQ_API_KEY", "").strip()
    if not groq_key:
        return
    if not groq_key.startswith("gsk_"):
        raise ValueError("GROQ_API_KEY must be a Groq key.")
    # Use only the Groq key for Groq; do not send an OpenAI key there.
    os.environ["OPENAI_API_KEY"] = groq_key
    os.environ["OPENAI_BASE_URL"] = "https://api.groq.com/openai/v1"
    os.environ["OPENAI_MODEL"] = os.environ["GROQ_MODEL"]
    os.environ.pop("OPENAI_ORG_ID", None)
    os.environ.pop("OPENAI_PROJECT_ID", None)


async def run():
    configure_model_provider()
    import bot as app

    if os.getenv("GROQ_API_KEY", "").strip():
        async def ask_groq(chat_id, question):
            history = await app.get_history(chat_id)
            response = await app.openai_client.chat.completions.create(
                model=app.OPENAI_MODEL,
                messages=[
                    {
                        "role": "system",
                        "content": (
                            "Ты Telegram-бот AI Knowledge Bot. Отвечай на языке вопроса, "
                            "ясно и по существу. В этом режиме у тебя нет доступа к поиску. "
                            "Не выдумывай факты или ссылки."
                        ),
                    },
                    *history,
                    {"role": "user", "content": question},
                ],
                max_completion_tokens=1536,
            )
            answer = (response.choices[0].message.content or "").strip()
            if not answer:
                raise RuntimeError("Groq returned an empty answer.")
            return answer, []

        app.ask_openai = ask_groq

    HEARTBEAT.unlink(missing_ok=True)
    task = None

    async def start_health():
        nonlocal task
        await app.bot.me()
        task = asyncio.create_task(beat())

    app.dp.startup.register(start_health)
    try:
        await app.main()
    finally:
        if task is not None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
        HEARTBEAT.unlink(missing_ok=True)


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode in {"init", "run"}:
        os.environ["DATABASE_URL"] = database_url()
        sys.path.insert(0, "/app")
        asyncio.run(init_database() if mode == "init" else run())
    elif mode == "live":
        sys.exit(0 if live() else 1)
    elif mode == "ready":
        sys.exit(0 if asyncio.run(ready()) else 1)
    else:
        sys.exit("Expected init, run, live or ready")
