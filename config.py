import os
import re
from pathlib import Path

from dotenv import load_dotenv
from bale import Bot


# تنظیمات اولیه

load_dotenv(Path(__file__).with_name(".env"))

TOKEN = os.getenv("BALE_BOT_TOKEN")

if not TOKEN:
    raise ValueError("توکن ربات در فایل .env پیدا نشد!")

bot = Bot(token=TOKEN)

DB_NAME = Path(__file__).with_name("bot_data.db")

user_messages = {}

MAX_MESSAGES = 5
TIME_LIMIT = 10
MAX_WARNINGS = 3

LINK_PATTERN = re.compile(
    r"(https?://|www\.|t\.me/|ble\.ir/|bale\.ai/|"
    r"\b[a-zA-Z0-9-]+\.(com|ir|net|org|info|me|io)\b)",
    re.IGNORECASE
)

DEFAULT_WELCOME = "سلام {name} عزیز! به گروه {group} خوش آمدی 🌹"
