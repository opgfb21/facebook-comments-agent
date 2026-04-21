import os
import aiosqlite

from constants import DB_PATH


async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            '''
            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                agent_status TEXT DEFAULT 'stopped',
                system_token TEXT,
                verify_token TEXT
            )
            '''
        )

        await db.execute(
            '''
            CREATE TABLE IF NOT EXISTS stopwords (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT UNIQUE
            )
            '''
        )

        await db.execute(
            '''
            CREATE TABLE IF NOT EXISTS allowed_words (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                word TEXT UNIQUE
            )
            '''
        )

        await db.execute(
            '''
            CREATE TABLE IF NOT EXISTS pages (
                page_id TEXT PRIMARY KEY,
                name TEXT,
                access_token TEXT
            )
            '''
        )

        await db.execute(
            '''
            CREATE TABLE IF NOT EXISTS action_logs (
                comment_id TEXT PRIMARY KEY,
                page_id TEXT,
                user_name TEXT,
                action TEXT,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
            )
            '''
        )

        async with db.execute("SELECT COUNT(*) FROM settings") as cursor:
            row = await cursor.fetchone()
            if row[0] == 0:
                await db.execute(
                    "INSERT INTO settings (agent_status, system_token, verify_token) VALUES (?, ?, ?)",
                    ("stopped", os.getenv("META_SYSTEM_USER_TOKEN"), os.getenv("META_VERIFY_TOKEN")),
                )

        await db.commit()
