import inspect
import sqlite3
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import bot
import db
import main


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_DB_PATH = str(PROJECT_ROOT / "agent.db")


class FakeGraphResponse:
    def __init__(self, payload):
        self.payload = payload

    async def json(self):
        return self.payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


class FakeAwaitableResponse:
    def __init__(self, payload):
        self.payload = payload

    def __await__(self):
        async def _inner():
            return self.payload

        return _inner().__await__()


class FakeSession:
    def __init__(self, calls):
        self.calls = calls

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def post(self, url, data=None, json=None):
        self.calls.append((url, data, json))
        if "sendMessage" in url:
            return FakeAwaitableResponse({"ok": True})
        if url.endswith("/comments"):
            return FakeGraphResponse({"id": "reply123"})
        return FakeGraphResponse({"success": True})


@pytest.mark.parametrize(
    ("module_name", "value"),
    [
        ("main.DB_PATH", main.DB_PATH),
        ("bot.DB_PATH", getattr(bot, "DB_PATH", None)),
        ("db.DB_PATH", db.DB_PATH),
    ],
)
def test_modules_share_same_absolute_db_path(module_name, value):
    assert value == EXPECTED_DB_PATH, f"{module_name} should point to {EXPECTED_DB_PATH}, got {value!r}"


@pytest.mark.asyncio
async def test_duplicate_comment_processing_is_idempotent(tmp_path, monkeypatch, capsys):
    test_db = tmp_path / "agent.db"
    conn = sqlite3.connect(test_db)
    conn.executescript(
        """
        CREATE TABLE settings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_status TEXT DEFAULT 'stopped',
            system_token TEXT,
            verify_token TEXT
        );
        CREATE TABLE stopwords (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            word TEXT UNIQUE
        );
        CREATE TABLE allowed_words (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            word TEXT UNIQUE
        );
        CREATE TABLE pages (
            page_id TEXT PRIMARY KEY,
            name TEXT,
            access_token TEXT
        );
        CREATE TABLE action_logs (
            comment_id TEXT PRIMARY KEY,
            page_id TEXT,
            user_name TEXT,
            action TEXT,
            timestamp DATETIME DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO settings (agent_status) VALUES ('running');
        INSERT INTO pages (page_id, name, access_token) VALUES ('page-1', 'Test Page', 'token-1');
        """
    )
    conn.commit()
    conn.close()

    calls = []
    monkeypatch.setattr(main, "DB_PATH", str(test_db))
    monkeypatch.setattr(main, "evaluate_comment", _fake_reply)
    monkeypatch.setattr(main.aiohttp, "ClientSession", lambda: FakeSession(calls))

    payload = {
        "object": "page",
        "entry": [
            {
                "id": "page-1",
                "changes": [
                    {
                        "field": "feed",
                        "value": {
                            "item": "comment",
                            "verb": "add",
                            "comment_id": "comment-1",
                            "message": "hello",
                            "from": {"id": "user-1", "name": "Tester"},
                        },
                    }
                ],
            }
        ],
    }

    await main.process_comment_task(payload)
    await main.process_comment_task(payload)

    output = capsys.readouterr().out
    assert "UNIQUE constraint failed" not in output

    conn = sqlite3.connect(test_db)
    rows = conn.execute("SELECT comment_id, action FROM action_logs").fetchall()
    conn.close()

    assert rows == [("comment-1", "reply")]
    assert len([url for url, *_ in calls if url.endswith("/comments")]) == 1


def test_telegram_menu_buttons_have_handlers():
    source = inspect.getsource(bot)
    assert '@dp.callback_query(F.data == "menu_logs")' in source
    assert '@dp.callback_query(F.data == "menu_settings")' in source
    assert '@dp.callback_query(F.data.startswith("page_info_"))' in source


async def _fake_reply(comment_text, stopwords, allowed_words):
    return {"action": "reply", "reply_text": f"Reply to: {comment_text}"}
