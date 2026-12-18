"""Run the unchanged Lab 2 bot and expose exec probes to Kubernetes."""

import asyncio
import os
import sys
import time
from contextlib import suppress
from pathlib import Path

HEARTBEAT = Path("/tmp/bot-heartbeat")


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
        connection = await asyncpg.connect(os.environ["DATABASE_URL"], timeout=2)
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


async def run():
    import bot as app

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
    if mode == "run":
        asyncio.run(run())
    elif mode == "live":
        sys.exit(0 if live() else 1)
    elif mode == "ready":
        sys.exit(0 if asyncio.run(ready()) else 1)
    else:
        sys.exit("Expected run, live or ready")
