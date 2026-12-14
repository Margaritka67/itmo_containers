import asyncio
import os

import asyncpg
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL", "").strip()


async def main() -> None:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not set.")

    connection = await asyncpg.connect(DATABASE_URL)

    try:
        await connection.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id BIGSERIAL PRIMARY KEY,
                chat_id BIGINT NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
        """)

        await connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_messages_chat_id_id
            ON messages (chat_id, id DESC);
        """)

        print("Database initialized successfully.")

    finally:
        await connection.close()


if __name__ == "__main__":
    asyncio.run(main())
