import asyncio
import logging
import os
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-6.2-astra").strip()
DATABASE_PATH = os.getenv("DATABASE_PATH", "/app/data/bot.db")
HISTORY_LIMIT = int(os.getenv("HISTORY_LIMIT", "8"))

SYSTEM_INSTRUCTIONS = """
Ты - AI Knowledge Bot, полезный русскоязычный исследовательский помощник.
Отвечай ясно, структурированно и по существу. Если вопрос касается актуальных
событий, последних версий, текущих цен, свежих исследований или фактов, которые
могли измениться, используй веб-поиск. Для стабильных общеизвестных вопросов
можешь отвечать без поиска. Не выдумывай источники и факты. Если использовал
веб-поиск, сохраняй ссылки на источники в ответе, когда они доступны.
Если информации недостаточно, прямо скажи об этом.
"""

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("ai-knowledge-bot")

if not TELEGRAM_BOT_TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN is not set. Copy .env.example to .env and configure it.")
if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY is not set. Copy .env.example to .env and configure it.")

Path(DATABASE_PATH).parent.mkdir(parents=True, exist_ok=True)

openai_client = AsyncOpenAI(api_key=OPENAI_API_KEY)
bot = Bot(token=TELEGRAM_BOT_TOKEN)
dp = Dispatcher()


async def init_database() -> None:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_messages_chat_id_id ON messages(chat_id, id)"
        )
        await db.commit()


async def save_message(chat_id: int, role: str, content: str) -> None:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute(
            "INSERT INTO messages(chat_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (chat_id, role, content, datetime.now(timezone.utc).isoformat()),
        )
        await db.commit()


async def get_history(chat_id: int) -> list[dict[str, str]]:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        cursor = await db.execute(
            """
            SELECT role, content FROM messages
            WHERE chat_id = ?
            ORDER BY id DESC LIMIT ?
            """,
            (chat_id, HISTORY_LIMIT),
        )
        rows = await cursor.fetchall()

    rows.reverse()
    return [{"role": role, "content": content} for role, content in rows]


async def clear_history(chat_id: int) -> None:
    async with aiosqlite.connect(DATABASE_PATH) as db:
        await db.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
        await db.commit()


def extract_sources(response) -> list[tuple[str, str]]:
    """Collect URL citations returned by the Responses API web-search tool."""
    found = []
    seen = set()

    for item in getattr(response, "output", []) or []:
        if getattr(item, "type", None) != "message":
            continue
        for content in getattr(item, "content", []) or []:
            for annotation in getattr(content, "annotations", []) or []:
                if getattr(annotation, "type", None) != "url_citation":
                    continue
                url = getattr(annotation, "url", None)
                title = getattr(annotation, "title", None) or url
                if url and url not in seen:
                    seen.add(url)
                    found.append((title, url))
    return found


async def ask_openai(chat_id: int, question: str) -> tuple[str, list[tuple[str, str]]]:
    history = await get_history(chat_id)
    response = await openai_client.responses.create(
        model=OPENAI_MODEL,
        instructions=SYSTEM_INSTRUCTIONS,
        tools=[{"type": "web_search"}],
        tool_choice="auto",
        input=history + [{"role": "user", "content": question}],
    )
    answer = (response.output_text or "").strip()
    if not answer:
        answer = "Не удалось сформировать текстовый ответ. Попробуй переформулировать вопрос."
    return answer, extract_sources(response)


async def send_long_answer(message: Message, text: str) -> None:
    # Telegram text messages are limited to 4096 characters.
    chunk_size = 3900
    for start in range(0, len(text), chunk_size):
        await message.answer(text[start:start + chunk_size])


@dp.message(CommandStart())
async def start_handler(message: Message) -> None:
    await message.answer(
        "Привет! Я AI Knowledge Bot.\n\n"
        "Задай вопрос — я отвечу с помощью OpenAI и при необходимости "
        "сам поищу актуальную информацию в интернете.\n\n"
        "Команды:\n"
        "/help — помощь\n"
        "/clear — очистить историю диалога"
    )


@dp.message(Command("help"))
async def help_handler(message: Message) -> None:
    await message.answer(
        "Просто отправь мне вопрос обычным сообщением.\n"
        "Я самостоятельно решу, нужен ли поиск в интернете.\n\n"
        "/clear — удалить сохранённую историю этого чата."
    )


@dp.message(Command("clear"))
async def clear_handler(message: Message) -> None:
    if message.chat:
        await clear_history(message.chat.id)
    await message.answer("История этого чата очищена.")


@dp.message(F.text)
async def text_handler(message: Message) -> None:
    question = (message.text or "").strip()
    if not question or not message.chat:
        return

    status = await message.answer("Изучаю вопрос…")
    try:
        answer, sources = await ask_openai(message.chat.id, question)
        await save_message(message.chat.id, "user", question)
        await save_message(message.chat.id, "assistant", answer)

        if sources:
            answer += "\n\nИсточники:\n" + "\n".join(
                f"• {title}: {url}" for title, url in sources
            )

        await status.delete()
        await send_long_answer(message, answer)
    except Exception:
        logger.exception("Failed to process a Telegram message")
        await status.edit_text(
            "Не получилось обработать запрос. Проверь настройки API и попробуй позже."
        )


async def main() -> None:
    await init_database()
    logger.info("Starting bot with model %s", OPENAI_MODEL)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        await openai_client.close()


if __name__ == "__main__":
    asyncio.run(main())
