import asyncio
import logging
import sqlite3
import time

import aiohttp

from config import TOKEN, MAX_MESSAGES, TIME_LIMIT, MAX_WARNINGS, user_messages, bot
from database import add_warning


logger = logging.getLogger(__name__)
ADMIN_CACHE_TTL = 30
ADMIN_CACHE_FAILURE_TTL = 5
_admin_cache = {}
_last_cache_cleanup = 0
_last_spam_cleanup = 0


class BaleAPIError(RuntimeError):
    """خطا در پاسخ API بله."""


async def clear_bot_commands():
    """فهرست فرمان‌های ثبت‌شده در منوی بله را پاک می‌کند."""
    url = f"https://tapi.bale.ai/bot{TOKEN}/deleteMyCommands"
    timeout = aiohttp.ClientTimeout(total=10)

    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json={}) as response:
                result = await response.json()

                if (
                    response.status != 200
                    or not isinstance(result, dict)
                    or not result.get("ok")
                ):
                    logger.warning("Could not clear the bot command list.")
                    return False

        logger.info("Bot command list cleared.")
        return True

    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
        logger.warning("Error while clearing bot commands: %s", type(error).__name__)
        return False


async def get_admin_ids(chat_id):
    """شناسه مدیران را مستقیماً از بله دریافت می‌کند."""
    admins = await bot.get_chat_administrators(chat_id)
    return {
        str(admin.user.id)
        for admin in (admins or [])
        if getattr(admin, "user", None) is not None
    }


async def get_cached_admin_ids(chat_id):
    """فهرست مدیران را فقط برای فیلتر پیام‌ها موقت نگه می‌دارد."""
    chat_key = str(chat_id)
    now = time.monotonic()
    cached = _admin_cache.get(chat_key)

    if cached and cached[0] > now:
        return cached[1].copy()

    try:
        admin_ids = await get_admin_ids(chat_id)
    except Exception as error:
        # خطای کتابخانه بله نباید جلوی فیلتر پیام‌های عادی را بگیرد.
        _admin_cache[chat_key] = (now + ADMIN_CACHE_FAILURE_TTL, set())
        logger.warning("Failed to get administrators for message filtering: %s", type(error).__name__)
        return set()

    global _last_cache_cleanup
    if len(_admin_cache) > 100 and now - _last_cache_cleanup > ADMIN_CACHE_TTL:
        for key, value in list(_admin_cache.items()):
            if value[0] <= now:
                _admin_cache.pop(key, None)
        _last_cache_cleanup = now

    _admin_cache[chat_key] = (now + ADMIN_CACHE_TTL, admin_ids)
    return admin_ids.copy()


def clear_admin_cache():
    _admin_cache.clear()


# بررسی پیام‌های پشت سر هم

def check_spam(chat_id, user_id):
    global _last_spam_cleanup
    now = time.monotonic()
    key = (str(chat_id), str(user_id))

    if len(user_messages) > 500 and now - _last_spam_cleanup > TIME_LIMIT:
        for old_key, timestamps in list(user_messages.items()):
            if not timestamps or now - timestamps[-1] >= TIME_LIMIT:
                user_messages.pop(old_key, None)
        _last_spam_cleanup = now
    recent_messages = user_messages.get(key, [])
    recent_messages = [
        timestamp for timestamp in recent_messages
        if now - timestamp < TIME_LIMIT
    ]
    recent_messages.append(now)
    user_messages[key] = recent_messages

    if len(recent_messages) >= MAX_MESSAGES:
        user_messages[key] = []
        return True

    return False


# محدود کردن اعضا

async def set_member_restriction(chat_id, user_id, can_send, until_date=None):
    url = f"https://tapi.bale.ai/bot{TOKEN}/restrictChatMember"
    timeout = aiohttp.ClientTimeout(total=10)

    permissions = {
        "can_send_messages": can_send,
        "can_send_media_messages": can_send,
        "can_send_other_messages": can_send,
        "can_add_web_page_previews": can_send,
        "can_send_polls": can_send,
    }
    payload = {
        "chat_id": chat_id,
        "user_id": user_id,
        "permissions": permissions,
    }

    if until_date is not None:
        payload["until_date"] = until_date

    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(url, json=payload) as response:
                result = await response.json()

                if (
                    response.status != 200
                    or not isinstance(result, dict)
                    or not result.get("ok")
                ):
                    raise BaleAPIError("درخواست محدودسازی توسط API بله پذیرفته نشد.")

    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as error:
        raise BaleAPIError("ارتباط با API بله برقرار نشد.") from error

    return True


# رسیدگی به تخلف‌ها

async def handle_violation(message, reason):
    try:
        await message.delete()
    except Exception as error:
        logger.warning("Failed to delete violating message: %s", type(error).__name__)

    user_id = str(message.from_user.id)
    chat_id = str(message.chat_id)

    try:
        warning_count = add_warning(chat_id, user_id)
        warning_text = f"تعداد هشدارهای شما: {warning_count}/{MAX_WARNINGS}"
    except sqlite3.Error as error:
        logger.error("Failed to save warning to database: %s", type(error).__name__)
        warning_text = "ثبت تعداد هشدارها با خطا روبه‌رو شد."

    try:
        await message.reply(
            f"⚠️ پیام شما به دلیل {reason} حذف شد.\n"
            f"{warning_text}"
        )
    except Exception as error:
        logger.warning("Failed to send warning message: %s", type(error).__name__)
