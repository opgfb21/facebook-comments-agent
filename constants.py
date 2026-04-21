from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = str(BASE_DIR / "agent.db")
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID", "1701192318")
