import logging
import sqlite3
import time

from bale import Message

from config import bot, MAX_WARNINGS, LINK_PATTERN
from database import (
    init_database, record_member_activity, get_welcome_settings,
    format_welcome, get_today_activity, get_recent_activity,
    set_welcome_text, set_welcome_status, reset_welcome,
    get_warnings, reset_warnings, get_content_setting, get_content_settings,
    set_content_setting,
    record_admin_action, get_admin_stats, CONTENT_TYPES
)
from services import (
    clear_bot_commands, get_admin_ids, get_cached_admin_ids,
    clear_admin_cache, check_spam,
    set_member_restriction, handle_violation
)


logger = logging.getLogger(__name__)

ADMIN_COMMANDS = {
    "/adminstats", "/members", "/activity", "/setwelcome", "/welcome",
    "/resetwelcome", "/warnings", "/resetwarnings", "/ban", "/unban",
    "/mute", "/unmute", "/content",
}

PANEL_DESCRIPTION = (
    "🛠 فهرست دستورات ربات\n\n"
    "🔹 دستورات عمومی\n"
    "/start - شروع کار با ربات\n"
    "/panel - نمایش همین فهرست دستورات\n"
    "/test - بررسی فعال بودن ربات\n\n"
    "🔸 مدیریت اعضا (مخصوص مدیران)\n"
    "/members - مشاهده تعداد اعضای گروه\n"
    "/ban - مسدود کردن کاربر (با ریپلای)\n"
    "/unban - رفع مسدودی کاربر (با ریپلای)\n"
    "/mute 10 - سکوت کاربر برای ۱۰ دقیقه (با ریپلای و تعیین مدت)\n"
    "/unmute - رفع سکوت کاربر (با ریپلای)\n"
    "/warnings - مشاهده هشدارهای کاربر (با ریپلای)\n"
    "/resetwarnings - پاک کردن هشدارهای کاربر (با ریپلای)\n\n"
    "🔸 گزارش‌ها (مخصوص مدیران)\n"
    "/activity - مشاهده ۱۰ فعالیت اخیر گروه\n"
    "/activity today - گزارش ورود و خروج امروز\n"
    "/adminstats - گزارش عملکرد مدیران\n"
    "/adminstats today - گزارش عملکرد امروز\n"
    "/adminstats week - گزارش عملکرد ۷ روز اخیر\n\n"
    "🔸 تنظیمات خوشامدگویی (مخصوص مدیران)\n"
    "/welcome - مشاهده وضعیت خوشامدگویی\n"
    "/welcome on - فعال‌سازی خوشامدگویی\n"
    "/welcome off - غیرفعال‌سازی خوشامدگویی\n"
    "/setwelcome متن - تغییر متن خوشامدگویی\n"
    "/resetwelcome - بازگرداندن متن پیش‌فرض\n\n"
    "🔸 تنظیمات محتوا (مخصوص مدیران)\n"
    "/content - مشاهده تنظیمات محتوا\n"
    "/content photo on/off - تنظیم ارسال عکس\n"
    "/content video on/off - تنظیم ارسال ویدئو\n"
    "/content file on/off - تنظیم ارسال فایل و سند\n"
    "/content sticker on/off - تنظیم ارسال استیکر\n"
    "/content gif on/off - تنظیم ارسال GIF\n"
    "/content audio on/off - تنظیم ارسال صوت و موسیقی\n"
    "/content forward on/off - تنظیم ارسال پیام فورواردی\n\n"
    "برای دستورهایی که عبارت «با ریپلای» دارند، ابتدا روی پیام کاربر هدف ریپلای کنید.\n"
    "دستورهای مدیریتی فقط توسط مدیران گروه اجرا می‌شوند."
)


def log_admin_action(message, action, target_id=None, details=None):
    try:
        record_admin_action(
            message.chat_id,
            message.from_user,
            action,
            target_id,
            details
        )
    except sqlite3.Error as error:
        logger.warning("Failed to save admin action to database: %s", type(error).__name__)


# آماده شدن ربات

@bot.event
async def on_ready():
    init_database()
    clear_admin_cache()
    await clear_bot_commands()

    logger.info("Bot connected and database is ready.")
    logger.info("Bot is ready. Open the Bale messenger and send /start to your bot to begin.")


# ورود اعضای جدید

@bot.event
async def on_member_chat_join(message, chat, user):

    try:
        if str(user.id) == str(bot.user.id):
            return

        # ثبت ورود در دیتابیس
        record_member_activity(
            chat.id,
            user,
            "join"
        )

        # بررسی تنظیمات خوشامدگویی
        welcome_text, enabled = get_welcome_settings(chat.id)

        if not enabled:
            return

        final_text = format_welcome(
            user,
            chat,
            welcome_text
        )

        await chat.send(final_text)

    except sqlite3.Error as error:
        logger.warning("Failed to record member join: %s", type(error).__name__)
    except Exception as error:
        logger.warning("Failed to send welcome message: %s", type(error).__name__)


# خروج اعضا

@bot.event
async def on_member_chat_leave(message, chat, user):

    try:
        if str(user.id) == str(bot.user.id):
            return

        # ثبت خروج در دیتابیس
        record_member_activity(
            chat.id,
            user,
            "leave"
        )

    except sqlite3.Error as error:
        logger.warning("Failed to record member leave: %s", type(error).__name__)


# دریافت پیام‌ها و دستورات

@bot.event
async def on_message(message: Message):

    if not message.from_user:
        return

    content = (
        message.text or message.caption or ""
    ).strip()

    user_id = str(message.from_user.id)
    chat_id = str(message.chat_id)

    command = content.split()[0].split("@")[0] if content else ""

    # دستورات عمومی

    if command == "/start":
        await message.reply(
            "سلام! ربات مدیریت گروه فعال است.\n"
            "برای مشاهده فهرست همه دستورات، /panel را ارسال کنید."
        )
        return

    if command == "/panel":
        try:
            await message.reply(PANEL_DESCRIPTION)
        except Exception as error:
            logger.warning("Failed to send command panel: %s", type(error).__name__)
        return

    if command == "/test":
        await message.reply(
            "ربات با موفقیت کار می‌کند!"
        )
        return

    # برای دستورات مدیریتی، سطح دسترسی همیشه از بله بررسی می‌شود.
    admin_ids = None
    is_admin = False

    if command in ADMIN_COMMANDS:
        try:
            admin_ids = await get_admin_ids(message.chat_id)
        except Exception as error:
            logger.warning("Failed to check administrators: %s", type(error).__name__)
            await message.reply("❌ در حال حاضر امکان بررسی دسترسی مدیران وجود ندارد.")
            return

        is_admin = user_id in admin_ids

    # گزارش عملکرد مدیران

    if command == "/adminstats":
        if not is_admin:
            await message.reply("⛔ فقط مدیران اجازه مشاهده این گزارش را دارند.")
            return

        parts = content.split()
        period = parts[1].lower() if len(parts) > 1 else "all"
        if period not in ("all", "today", "week") or len(parts) > 2:
            await message.reply(
                "روش استفاده:\n/adminstats\n/adminstats today\n/adminstats week"
            )
            return

        admins, actions, recent = get_admin_stats(chat_id, period)
        title = {
            "all": "کل سابقه ثبت‌شده",
            "today": "امروز",
            "week": "هفت روز اخیر"
        }[period]

        if not admins:
            await message.reply(f"برای «{title}» هنوز عملکردی از مدیران ثبت نشده است.")
            return

        report = f"📊 گزارش عملکرد مدیران ({title})\n\n"
        report += "تعداد اقدامات هر مدیر:\n"
        for admin_id, admin_name, count in admins:
            report += f"- {admin_name} | شناسه: {admin_id} | {count} اقدام\n"

        if actions:
            action_names = {
                "ban": "بن کردن",
                "unban": "آن‌بن کردن",
                "mute": "میوت کردن",
                "unmute": "آن‌میوت کردن",
                "set_welcome": "تغییر متن خوشامدگویی",
                "welcome_on": "فعال کردن خوشامدگویی",
                "welcome_off": "غیرفعال کردن خوشامدگویی",
                "reset_welcome": "بازنشانی خوشامدگویی",
                "reset_warnings": "پاک کردن هشدارها",
                "content_setting": "تغییر تنظیمات محتوا"
            }
            report += "\nتفکیک نوع اقدامات:\n"
            for action, count in actions:
                report += f"- {action_names.get(action, action)}: {count}\n"

        if recent:
            report += "\nآخرین اقدامات ثبت‌شده:\n"
            for admin_name, action, target_id, details, created_at in recent:
                target = f" | کاربر هدف: {target_id}" if target_id else ""
                extra = f" | {details}" if details else ""
                action_title = action_names.get(action, action)
                report += (
                    f"- {admin_name}: {action_title}{target}{extra}\n"
                    f"  {created_at.replace('T', ' ')}\n"
                )

        await message.reply(report[:4000])
        return

    # تعداد اعضای گروه

    if command == "/members":

        if not is_admin:
            await message.reply(
                "⛔ فقط مدیران اجازه استفاده از این دستور را دارند."
            )
            return

        try:
            members_count = await bot.get_chat_members_count(
                message.chat_id
            )

            await message.reply(
                f"👥 تعداد فعلی اعضای گروه: {members_count}"
            )

        except Exception as error:
            logger.warning("Failed to get member count: %s", type(error).__name__)

            await message.reply(
                "❌ دریافت تعداد اعضای گروه ناموفق بود. "
                "دسترسی ربات را بررسی کن."
            )

        return

    # گزارش فعالیت اعضا

    if command == "/activity":

        if not is_admin:
            await message.reply(
                "⛔ فقط مدیران اجازه استفاده از این دستور را دارند."
            )
            return

        parts = content.split(maxsplit=1)

        option = (
            parts[1].lower().strip()
            if len(parts) > 1
            else ""
        )

        # گزارش روزانه
        if option == "today":

            joins, leaves, activities = get_today_activity(
                chat_id
            )

            total = joins + leaves

            report = (
                "📊 گزارش فعالیت امروز گروه\n\n"
                f"🟢 تعداد ورودها: {joins}\n"
                f"🔴 تعداد خروج‌ها: {leaves}\n"
                f"📌 مجموع فعالیت‌ها: {total}\n"
            )

            if activities:
                report += "\nآخرین فعالیت‌های امروز:\n"

                for item in activities:
                    target_id, name, action, created_at = item

                    action_text = (
                        "🟢 ورود"
                        if action == "join"
                        else "🔴 خروج"
                    )

                    report += (
                        f"\n{action_text} | {name}\n"
                        f"شناسه: {target_id}\n"
                        f"زمان: {created_at.replace('T', ' ')}\n"
                    )

            else:
                report += "\nامروز فعالیتی ثبت نشده است."

            await message.reply(report)
            return

        # گزارش ۱۰ فعالیت اخیر
        if option == "":
            activities = get_recent_activity(
                chat_id,
                10
            )

            if not activities:
                await message.reply(
                    "📋 هنوز فعالیتی برای این گروه ثبت نشده است."
                )
                return

            report = "📋 آخرین ۱۰ فعالیت گروه:\n"

            for item in activities:
                target_id, name, action, created_at = item

                action_text = (
                    "🟢 ورود"
                    if action == "join"
                    else "🔴 خروج"
                )

                report += (
                    f"\n{action_text} | {name}\n"
                    f"شناسه: {target_id}\n"
                    f"زمان: {created_at.replace('T', ' ')}\n"
                )

            await message.reply(report)
            return

        await message.reply(
            "⚠️ روش استفاده:\n"
            "/activity\n"
            "/activity today"
        )
        return

    # تنظیم خوشامدگویی

    if command == "/setwelcome":

        if not is_admin:
            await message.reply(
                "⛔ فقط مدیران اجازه تغییر پیام خوشامدگویی را دارند."
            )
            return

        new_text = content.partition(" ")[2].strip()

        if not new_text:
            await message.reply(
                "⚠️ روش استفاده:\n"
                "/setwelcome سلام {name} عزیز، به {group} خوش آمدی!"
            )
            return

        if len(new_text) > 1000:
            await message.reply(
                "⚠️ متن خوشامدگویی نباید بیشتر از ۱۰۰۰ کاراکتر باشد."
            )
            return

        set_welcome_text(chat_id, new_text)
        log_admin_action(
            chat_id, message.from_user, "set_welcome",
            details="تغییر متن خوشامدگویی"
        )

        await message.reply(
            "✅ پیام خوشامدگویی گروه با موفقیت تغییر کرد."
        )
        return

    # فعال و غیرفعال کردن خوشامدگویی

    if command == "/welcome":

        if not is_admin:
            await message.reply(
                "⛔ فقط مدیران اجازه تغییر تنظیمات را دارند."
            )
            return

        parts = content.split(maxsplit=1)

        if len(parts) == 1:
            welcome_text, enabled = get_welcome_settings(chat_id)

            status = "فعال ✅" if enabled else "غیرفعال ❌"

            await message.reply(
                f"وضعیت خوشامدگویی: {status}\n\n"
                f"پیام فعلی:\n{welcome_text}\n\n"
                "برای فعال‌سازی: /welcome on\n"
                "برای غیرفعال‌سازی: /welcome off"
            )
            return

        option = parts[1].lower().strip()

        if option == "on":
            set_welcome_status(chat_id, True)
            log_admin_action(chat_id, message.from_user, "welcome_on")

            await message.reply(
                "✅ خوشامدگویی فعال شد."
            )

        elif option == "off":
            set_welcome_status(chat_id, False)
            log_admin_action(chat_id, message.from_user, "welcome_off")

            await message.reply(
                "🔕 خوشامدگویی غیرفعال شد."
            )

        else:
            await message.reply(
                "⚠️ روش استفاده:\n"
                "/welcome on\n"
                "/welcome off"
            )

        return

    # بازگردانی پیام پیش‌فرض

    if command == "/resetwelcome":

        if not is_admin:
            await message.reply(
                "⛔ فقط مدیران اجازه استفاده از این دستور را دارند."
            )
            return

        reset_welcome(chat_id)
        log_admin_action(chat_id, message.from_user, "reset_welcome")

        await message.reply(
            "✅ پیام خوشامدگویی به حالت پیش‌فرض برگشت."
        )
        return

    # مشاهده هشدارها

    if command == "/warnings":

        if not is_admin:
            await message.reply(
                "⛔ فقط مدیران اجازه استفاده از این دستور را دارند."
            )
            return

        if (
            not message.reply_to_message
            or not message.reply_to_message.from_user
        ):
            await message.reply(
                "⚠️ روی پیام فرد موردنظر ریپلای کن."
            )
            return

        target_id = str(
            message.reply_to_message.from_user.id
        )

        count = get_warnings(chat_id, target_id)

        await message.reply(
            f"📋 تعداد هشدارهای کاربر {target_id}: "
            f"{count}/{MAX_WARNINGS}"
        )
        return

    # پاک کردن هشدارها

    if command == "/resetwarnings":

        if not is_admin:
            await message.reply(
                "⛔ فقط مدیران اجازه استفاده از این دستور را دارند."
            )
            return

        if (
            not message.reply_to_message
            or not message.reply_to_message.from_user
        ):
            await message.reply(
                "⚠️ روی پیام فرد موردنظر ریپلای کن."
            )
            return

        target_id = str(
            message.reply_to_message.from_user.id
        )

        if reset_warnings(chat_id, target_id):
            log_admin_action(chat_id, message.from_user, "reset_warnings", target_id)
            await message.reply(
                "✅ هشدارهای کاربر پاک شدند."
            )
        else:
            await message.reply(
                "این کاربر هیچ هشداری ندارد."
            )

        return

    # بن کردن عضو

    if command == "/ban":

        if not is_admin:
            await message.reply(
                "⛔ فقط مدیران اجازه استفاده از این دستور را دارند."
            )
            return

        if (
            not message.reply_to_message
            or not message.reply_to_message.from_user
        ):
            await message.reply(
                "⚠️ برای بن کردن، روی پیام فرد ریپلای کن."
            )
            return

        target_user = message.reply_to_message.from_user
        target_id = str(target_user.id)

        if target_id in admin_ids:
            await message.reply(
                "⚠️ نمی‌توانی مدیر گروه را بن کنی."
            )
            return

        if target_id == user_id:
            await message.reply(
                "⚠️ نمی‌توانی خودت را بن کنی."
            )
            return

        try:
            await bot.ban_chat_member(
                message.chat_id,
                target_user.id
            )
            log_admin_action(chat_id, message.from_user, "ban", target_id)

            await message.reply(
                f"🚫 کاربر {target_id} از گروه بن شد."
            )

        except Exception as error:
            await message.reply(
                "❌ خطا در بن کردن کاربر؛ دسترسی ربات را بررسی کن."
            )
            logger.warning("Failed to ban member: %s", type(error).__name__)

        return

    # آن‌بن کردن عضو

    if command == "/unban":

        if not is_admin:
            await message.reply(
                "⛔ فقط مدیران اجازه استفاده از این دستور را دارند."
            )
            return

        if (
            not message.reply_to_message
            or not message.reply_to_message.from_user
        ):
            await message.reply(
                "⚠️ روی یکی از پیام‌های قبلی فرد ریپلای کن."
            )
            return

        target_user = message.reply_to_message.from_user

        try:
            await bot.unban_chat_member(
                message.chat_id,
                target_user.id,
                only_if_banned=True
            )
            log_admin_action(chat_id, message.from_user, "unban", str(target_user.id))

            await message.reply(
                f"✅ محرومیت کاربر {target_user.id} برداشته شد."
            )

        except Exception as error:
            await message.reply(
                "❌ خطا در آن‌بن کردن کاربر."
            )
            logger.warning("Failed to unban member: %s", type(error).__name__)

        return

    # سکوت موقت عضو

    if command == "/mute":

        if not is_admin:
            await message.reply(
                "⛔ فقط مدیران اجازه استفاده از این دستور را دارند."
            )
            return

        if (
            not message.reply_to_message
            or not message.reply_to_message.from_user
        ):
            await message.reply(
                "⚠️ روی پیام فرد موردنظر ریپلای کن."
            )
            return

        parts = content.split()

        if len(parts) != 2 or not parts[1].isdigit():
            await message.reply(
                "⚠️ روش استفاده: /mute 10"
            )
            return

        minutes = int(parts[1])

        if minutes < 1 or minutes > 10080:
            await message.reply(
                "⚠️ مدت سکوت باید بین ۱ دقیقه تا ۷ روز باشد."
            )
            return

        target_user = message.reply_to_message.from_user
        target_id = str(target_user.id)

        if target_id in admin_ids:
            await message.reply(
                "⚠️ نمی‌توانی مدیر گروه را محدود کنی."
            )
            return

        if target_id == user_id:
            await message.reply(
                "⚠️ نمی‌توانی خودت را محدود کنی."
            )
            return

        until_date = int(time.time()) + minutes * 60

        try:
            await set_member_restriction(
                message.chat_id,
                target_user.id,
                False,
                until_date
            )
            log_admin_action(chat_id, message.from_user, "mute", target_id, f"{minutes} دقیقه")

            await message.reply(
                f"🔇 کاربر {target_id} به مدت "
                f"{minutes} دقیقه سکوت شد."
            )

        except Exception as error:
            await message.reply(
                "❌ خطا در محدود کردن کاربر؛ "
                "دسترسی ربات و پشتیبانی API را بررسی کن."
            )
            logger.warning("Failed to restrict member: %s", type(error).__name__)

        return

    # برداشتن سکوت عضو

    if command == "/unmute":

        if not is_admin:
            await message.reply(
                "⛔ فقط مدیران اجازه استفاده از این دستور را دارند."
            )
            return

        if (
            not message.reply_to_message
            or not message.reply_to_message.from_user
        ):
            await message.reply(
                "⚠️ روی پیام فرد موردنظر ریپلای کن."
            )
            return

        target_user = message.reply_to_message.from_user
        target_id = str(target_user.id)

        if target_id in admin_ids:
            await message.reply(
                "⚠️ این کاربر مدیر گروه است."
            )
            return

        try:
            await set_member_restriction(
                message.chat_id,
                target_user.id,
                True
            )
            log_admin_action(chat_id, message.from_user, "unmute", target_id)

            await message.reply(
                f"🔊 محدودیت ارسال پیام کاربر {target_id} برداشته شد."
            )

        except Exception as error:
            await message.reply(
                "❌ خطا در برداشتن محدودیت کاربر."
            )
            logger.warning("Failed to remove member restrictions: %s", type(error).__name__)

        return

    # تنظیمات کنترل محتوا

    if command == "/content":
        if not is_admin:
            await message.reply("⛔ فقط مدیران اجازه تغییر تنظیمات محتوا را دارند.")
            return

        parts = content.split()
        if len(parts) == 1:
            settings = get_content_settings(chat_id)
            report = "تنظیمات کنترل محتوا در این گروه:\n\n"
            for key, title in CONTENT_TYPES.items():
                status = "مجاز ✅" if settings[key] else "مسدود ❌"
                report += f"{title}: {status}\n"
            report += "\nروش تغییر: /content photo off\nبرای مجاز کردن: /content photo on"
            await message.reply(report)
            return

        if len(parts) != 3:
            await message.reply(
                "⚠️ روش استفاده: /content photo off\n"
                "انواع: photo, video, file, sticker, gif, audio, forward\n"
                "وضعیت: on یا off"
            )
            return

        content_type = parts[1].lower()
        status = parts[2].lower()
        if content_type not in CONTENT_TYPES or status not in ("on", "off"):
            await message.reply("⚠️ نوع محتوا یا وضعیت نامعتبر است. دستور /content را بررسی کن.")
            return

        enabled = status == "on"
        set_content_setting(chat_id, content_type, enabled)
        log_admin_action(
            chat_id, message.from_user, "content_setting",
            details=f"{content_type}={'on' if enabled else 'off'}"
        )
        status_text = "مجاز شد ✅" if enabled else "مسدود شد ❌"
        await message.reply(f"تنظیم ارسال {CONTENT_TYPES[content_type]}: {status_text}")
        return

    # برای پیام‌های عادی از فهرست مدیران با اعتبار کوتاه استفاده می‌شود.
    if admin_ids is None:
        admin_ids = await get_cached_admin_ids(chat_id)
        is_admin = user_id in admin_ids

    # فیلترهای محتوا و ضداسپم
    if is_admin:
        return

    detected_type = None
    if getattr(message, "photos", None):
        detected_type = "photo"
    elif getattr(message, "video", None):
        detected_type = "video"
    elif getattr(message, "document", None):
        detected_type = "file"
    elif getattr(message, "sticker", None):
        detected_type = "sticker"
    elif getattr(message, "animation", None):
        detected_type = "gif"
    elif getattr(message, "audio", None):
        detected_type = "audio"
    elif getattr(message, "forward_from", None) or getattr(message, "forward_from_chat", None):
        detected_type = "forward"

    if detected_type and not get_content_setting(chat_id, detected_type):
        await handle_violation(
            message,
            f"ارسال {CONTENT_TYPES[detected_type]} در این گروه مجاز نیست"
        )
        return

    if not content:
        return

    if check_spam(chat_id, user_id):
        await handle_violation(
            message,
            "ارسال پیام‌های بیش از حد"
        )
        return

    if LINK_PATTERN.search(content):
        await handle_violation(
            message,
            "ارسال لینک غیرمجاز"
        )
        return
