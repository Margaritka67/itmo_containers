import asyncio
import logging
import os
from html import escape

import asyncpg
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv()

TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini").strip()
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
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
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set.")

openai_client = AsyncOpenAI(api_key=OPENAI_API_KEY)
bot = Bot(token=TELEGRAM_BOT_TOKEN)
dp = Dispatcher()
db_pool: asyncpg.Pool | None = None


async def save_message(chat_id: int, role: str, content: str) -> None:
    assert db_pool is not None

    await db_pool.execute(
        """
        INSERT INTO messages (chat_id, role, content)
        VALUES ($1, $2, $3)
        """,
        chat_id,
        role,
        content,
    )


async def get_history(chat_id: int) -> list[dict[str, str]]:
    assert db_pool is not None

    rows = await db_pool.fetch(
        """
        SELECT role, content
        FROM messages
        WHERE chat_id = $1
        ORDER BY id DESC
        LIMIT $2
        """,
        chat_id,
        HISTORY_LIMIT,
    )

    rows = list(reversed(rows))

    return [
        {"role": row["role"], "content": row["content"]}
        for row in rows
    ]


async def clear_history(chat_id: int) -> None:
    assert db_pool is not None

    await db_pool.execute(
        "DELETE FROM messages WHERE chat_id = $1",
        chat_id,
    )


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
    global db_pool

    db_pool = await asyncpg.create_pool(
        DATABASE_URL,
        min_size=1,
        max_size=5,
    )

    logger.info("Connected to PostgreSQL")
    logger.info("Starting bot with model %s", OPENAI_MODEL)

    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()
        await openai_client.close()

        if db_pool is not None:
            await db_pool.close()


if __name__ == "__main__":
    asyncio.run(main())
