# Facebook Comments Agent

FastAPI + aiogram agent for Facebook Page comment moderation.

## What it does

- receives Meta Page webhook events
- evaluates new comments with LLM + local word lists
- hides spam / scam / gambling comments
- replies to benign comments
- stores page tokens and action logs in SQLite
- exposes a Telegram control panel

## Project layout

- `main.py` — FastAPI webhook receiver and comment processor
- `bot.py` — Telegram bot UI and page subscription flow
- `ai_processor.py` — OpenRouter-based moderation / reply decisioning
- `db.py` — SQLite schema bootstrap
- `constants.py` — shared DB path and admin chat config
- `tests/test_agent.py` — regression tests

## Quick start

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Run the webhook server:

```bash
uvicorn main:app --host 127.0.0.1 --port 8005
```

Run the Telegram bot:

```bash
python bot.py
```

Run tests:

```bash
pytest -q
```

## Current status

This is an early MVP.

Implemented:
- webhook verification endpoint
- background comment processing
- Telegram control menu
- page subscription persistence
- duplicate comment protection
- regression tests for DB-path consistency, duplicate processing, and Telegram handlers

Still needed:
- Meta `X-Hub-Signature-256` validation for webhook POSTs
- production service management
- richer moderation rules / seeded stopwords / allowed words
- event observability and better error logging

## Security note

Do not commit `.env`, SQLite databases, or logs. `.gitignore` excludes them.
