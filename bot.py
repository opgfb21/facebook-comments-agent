import asyncio
import os

import aiohttp
import aiosqlite
from aiogram import Bot, Dispatcher, F
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from dotenv import load_dotenv

from constants import DB_PATH
from db import init_db

load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()


def get_main_menu():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📋 FanPage List", callback_data="menu_pages")],
            [InlineKeyboardButton(text="📝 Action Log", callback_data="menu_logs")],
            [
                InlineKeyboardButton(text="▶️ Start", callback_data="agent_start"),
                InlineKeyboardButton(text="⏸️ Stop", callback_data="agent_stop"),
                InlineKeyboardButton(text="ℹ️ Status", callback_data="agent_status"),
            ],
            [InlineKeyboardButton(text="⚙️ Settings", callback_data="menu_settings")],
        ]
    )


def back_markup():
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 Назад", callback_data="main_menu")]]
    )


async def safe_edit(callback: CallbackQuery, text: str, reply_markup=None, parse_mode=None):
    try:
        await callback.message.edit_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
    except TelegramBadRequest:
        pass
    await callback.answer()


@dp.message(CommandStart())
async def cmd_start(message: Message):
    await message.answer(
        "👋 Привет! Я твой агент по управлению Meta Ads комментариями.\nВыбери нужное действие в меню ниже:",
        reply_markup=get_main_menu(),
    )


@dp.callback_query(F.data == "main_menu")
async def cb_main_menu(callback: CallbackQuery):
    await safe_edit(
        callback,
        "👋 Привет! Я твой агент по управлению Meta Ads комментариями.\nВыбери нужное действие в меню ниже:",
        reply_markup=get_main_menu(),
    )


@dp.callback_query(F.data == "agent_status")
async def cb_status(callback: CallbackQuery):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT agent_status FROM settings LIMIT 1") as cursor:
            row = await cursor.fetchone()
            status = row[0] if row else "unknown"

    emoji = "🟢" if status == "running" else "🔴"
    await safe_edit(
        callback,
        f"{emoji} Текущий статус агента: *{status.upper()}*",
        parse_mode="Markdown",
        reply_markup=back_markup(),
    )


@dp.callback_query(F.data.in_(["agent_start", "agent_stop"]))
async def cb_toggle_agent(callback: CallbackQuery):
    new_status = "running" if callback.data == "agent_start" else "stopped"
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("UPDATE settings SET agent_status = ?", (new_status,))
        await db.commit()

    emoji = "🟢" if new_status == "running" else "🔴"
    await safe_edit(
        callback,
        f"{emoji} Агент переведен в статус *{new_status.upper()}*.",
        parse_mode="Markdown",
        reply_markup=back_markup(),
    )


@dp.callback_query(F.data == "menu_pages")
async def cb_menu_pages(callback: CallbackQuery):
    await safe_edit(callback, "⏳ Подключаюсь к Facebook Graph API...")

    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT system_token FROM settings LIMIT 1") as cursor:
            row = await cursor.fetchone()
            system_token = row[0] if row else None

    if not system_token:
        await safe_edit(callback, "❌ System Token не найден в базе данных.", reply_markup=back_markup())
        return

    async with aiohttp.ClientSession() as session:
        async with session.get(
            "https://graph.facebook.com/v19.0/me/accounts",
            params={"access_token": system_token},
        ) as resp:
            data = await resp.json()

    if "error" in data:
        err_msg = data["error"].get("message", "Unknown error")
        await safe_edit(callback, f"❌ Ошибка Meta API:\n{err_msg}", reply_markup=back_markup())
        return

    pages = data.get("data", [])
    if not pages:
        await safe_edit(
            callback,
            "🤷‍♂️ Нет доступных FanPages.\n\nУбедись, что System User добавлен в Business Manager и ему выданы права на страницы (pages_manage_engagement, pages_read_engagement).",
            reply_markup=back_markup(),
        )
        return

    subscribed_count = 0
    async with aiosqlite.connect(DB_PATH) as db:
        async with aiohttp.ClientSession() as session:
            for page in pages:
                pid = page["id"]
                pname = page["name"]
                ptoken = page["access_token"]
                async with session.post(
                    f"https://graph.facebook.com/v19.0/{pid}/subscribed_apps",
                    data={"subscribed_fields": "feed", "access_token": ptoken},
                ) as sub_resp:
                    sub_data = await sub_resp.json()
                    if sub_data.get("success"):
                        subscribed_count += 1
                        await db.execute(
                            "INSERT OR REPLACE INTO pages (page_id, name, access_token) VALUES (?, ?, ?)",
                            (pid, pname, ptoken),
                        )
        await db.commit()

    kb = [[InlineKeyboardButton(text=f"✅ {page['name']}", callback_data=f"page_info_{page['id']}")] for page in pages]
    kb.append([InlineKeyboardButton(text="🔙 Назад", callback_data="main_menu")])

    await safe_edit(
        callback,
        f"✅ Успешно найдено и подписано страниц: *{subscribed_count}* из *{len(pages)}*\n\nАгент теперь слушает вебхуки (комментарии) для этих страниц.",
        parse_mode="Markdown",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb),
    )


@dp.callback_query(F.data.startswith("page_info_"))
async def cb_page_info(callback: CallbackQuery):
    page_id = callback.data.removeprefix("page_info_")
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT name, page_id FROM pages WHERE page_id = ?",
            (page_id,),
        ) as cursor:
            row = await cursor.fetchone()

    if not row:
        await safe_edit(callback, "❌ Страница не найдена в локальной базе.", reply_markup=back_markup())
        return

    name, page_id = row
    await safe_edit(
        callback,
        f"📄 *{name}*\nID страницы: `{page_id}`\nСтраница сохранена локально и подписана на feed webhook.",
        parse_mode="Markdown",
        reply_markup=back_markup(),
    )


@dp.callback_query(F.data == "menu_logs")
async def cb_menu_logs(callback: CallbackQuery):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute(
            "SELECT user_name, action, timestamp FROM action_logs ORDER BY timestamp DESC LIMIT 10"
        ) as cursor:
            rows = await cursor.fetchall()

    if not rows:
        text = "📝 Лог действий пока пуст. Агент ещё не отвечал и не скрывал комментарии."
    else:
        lines = ["📝 *Последние действия агента:*"]
        for user_name, action, timestamp in rows:
            icon = "💬" if action == "reply" else "🗑"
            lines.append(f"{icon} {timestamp} — {user_name} — `{action}`")
        text = "\n".join(lines)

    await safe_edit(callback, text, parse_mode="Markdown", reply_markup=back_markup())


@dp.callback_query(F.data == "menu_settings")
async def cb_menu_settings(callback: CallbackQuery):
    async with aiosqlite.connect(DB_PATH) as db:
        async with db.execute("SELECT agent_status, verify_token FROM settings LIMIT 1") as cursor:
            row = await cursor.fetchone()
        async with db.execute("SELECT COUNT(*) FROM stopwords") as cursor:
            stopwords_count = (await cursor.fetchone())[0]
        async with db.execute("SELECT COUNT(*) FROM allowed_words") as cursor:
            allowed_words_count = (await cursor.fetchone())[0]

    status = row[0] if row else "unknown"
    verify_token_present = "yes" if row and row[1] else "no"
    text = (
        "⚙️ *Текущие настройки*\n"
        f"• Статус агента: `{status}`\n"
        f"• Verify token в БД: `{verify_token_present}`\n"
        f"• Stopwords: `{stopwords_count}`\n"
        f"• Allowed words: `{allowed_words_count}`"
    )
    await safe_edit(callback, text, parse_mode="Markdown", reply_markup=back_markup())


async def main():
    await init_db()
    print("Telegram bot updated and started.")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
