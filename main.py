import os

import aiohttp
import aiosqlite
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse

from ai_processor import evaluate_comment
from constants import ADMIN_CHAT_ID, DB_PATH

load_dotenv()

app = FastAPI()

VERIFY_TOKEN = os.getenv("META_VERIFY_TOKEN")
BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")


async def send_tg_notification(text: str):
    if not BOT_TOKEN or not ADMIN_CHAT_ID:
        return

    try:
        async with aiohttp.ClientSession() as session:
            url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
            await session.post(
                url,
                json={
                    "chat_id": ADMIN_CHAT_ID,
                    "text": text,
                    "parse_mode": "Markdown",
                },
            )
    except Exception as e:
        print("Error sending TG notification:", e, flush=True)


async def _agent_is_running() -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT agent_status FROM settings LIMIT 1") as cursor:
            row = await cursor.fetchone()
            return bool(row and row[0] == "running")


async def _load_word_lists():
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT word FROM stopwords") as cursor:
            stopwords = [r[0] for r in await cursor.fetchall()]
        async with db.execute("SELECT word FROM allowed_words") as cursor:
            allowed_words = [r[0] for r in await cursor.fetchall()]
    return stopwords, allowed_words


async def _get_page_token(page_id: str):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT access_token FROM pages WHERE page_id=?", (page_id,)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else None


async def _action_already_logged(comment_id: str) -> bool:
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT 1 FROM action_logs WHERE comment_id=? LIMIT 1", (comment_id,)) as cursor:
            return await cursor.fetchone() is not None


async def _log_action(comment_id: str, page_id: str, user_name: str, action: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute(
            "INSERT OR IGNORE INTO action_logs (comment_id, page_id, user_name, action) VALUES (?, ?, ?, ?)",
            (comment_id, page_id, user_name, action),
        )
        await db.commit()


async def process_comment_task(payload: dict):
    if not await _agent_is_running():
        print("Agent is stopped. Ignoring webhook.", flush=True)
        return

    stopwords, allowed_words = await _load_word_lists()

    if payload.get("object") != "page":
        return

    for entry in payload.get("entry", []):
        page_id = entry.get("id")
        for change in entry.get("changes", []):
            if change.get("field") != "feed":
                continue

            value = change.get("value", {})
            if value.get("item") != "comment" or value.get("verb") != "add":
                continue

            comment_id = value.get("comment_id")
            message = value.get("message") or ""
            user_name = value.get("from", {}).get("name", "Unknown")
            from_id = value.get("from", {}).get("id", "")

            if not comment_id:
                continue

            if str(from_id) == str(page_id):
                continue

            if await _action_already_logged(comment_id):
                print(f"Comment {comment_id} already processed. Skipping.", flush=True)
                continue

            page_token = await _get_page_token(page_id)
            if not page_token:
                print(f"Token not found for page {page_id}", flush=True)
                continue

            print(f"Processing comment from {user_name}: {message}", flush=True)
            decision = await evaluate_comment(message, stopwords, allowed_words)
            action = decision.get("action", "ignore")
            reply_text = decision.get("reply_text", "")
            print(f"AI Decision: {action}", flush=True)

            try:
                async with aiohttp.ClientSession() as session:
                    if action == "hide":
                        url = f"https://graph.facebook.com/v19.0/{comment_id}"
                        async with session.post(
                            url,
                            data={"is_hidden": "true", "access_token": page_token},
                        ) as resp:
                            res = await resp.json()
                            if res.get("success"):
                                await _log_action(comment_id, page_id, user_name, "hide")
                                await send_tg_notification(
                                    f"🗑 *Скрыт спам/казино*\n👤 От: {user_name}\n📝 Текст: `{message}`"
                                )
                            else:
                                print("FB API Error:", res, flush=True)

                    elif action == "reply" and reply_text:
                        url = f"https://graph.facebook.com/v19.0/{comment_id}/comments"
                        async with session.post(
                            url,
                            data={"message": reply_text, "access_token": page_token},
                        ) as resp:
                            res = await resp.json()
                            if res.get("id"):
                                await _log_action(comment_id, page_id, user_name, "reply")
                                await send_tg_notification(
                                    f"💬 *Ответил на комментарий*\n👤 От: {user_name}\n📝 Его текст: `{message}`\n🤖 Ответ агента: `{reply_text}`"
                                )
                            else:
                                print("FB API Error:", res, flush=True)
            except Exception as e:
                print(f"Error executing Graph API action: {e}", flush=True)


@app.get("/webhook")
async def verify_webhook(request: Request):
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")

    if mode and token:
        if mode == "subscribe" and token == VERIFY_TOKEN:
            return PlainTextResponse(content=challenge)
        raise HTTPException(status_code=403, detail="Verification failed")

    raise HTTPException(status_code=400, detail="Missing parameters")


@app.post("/webhook")
async def receive_webhook(request: Request, background_tasks: BackgroundTasks):
    data = await request.json()
    print("WEBHOOK DATA:", data, flush=True)
    background_tasks.add_task(process_comment_task, data)
    return {"status": "ok"}
