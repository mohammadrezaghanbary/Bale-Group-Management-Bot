import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

from config import DB_NAME, DEFAULT_WELCOME


# انواع محتوایی که امکان محدود کردن آن‌ها وجود دارد
CONTENT_TYPES = {
    "photo": "عکس",
    "video": "ویدئو",
    "file": "فایل و سند",
    "sticker": "استیکر",
    "gif": "GIF",
    "audio": "صوت و موسیقی",
    "forward": "پیام فورواردی",
}


@contextmanager
def get_connection():
    """اتصال را باز می‌کند و بعد از پایان کار می‌بندد."""
    connection = sqlite3.connect(DB_NAME, timeout=10)

    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_database():
    with get_connection() as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS warnings (
                chat_id TEXT,
                user_id TEXT,
                warning_count INTEGER DEFAULT 0,
                PRIMARY KEY (chat_id, user_id)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS welcome_settings (
                chat_id TEXT PRIMARY KEY,
                welcome_text TEXT,
                enabled INTEGER DEFAULT 1
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS member_activity (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                user_name TEXT,
                action TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_member_activity_chat_date
            ON member_activity (chat_id, created_at)
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS content_settings (
                chat_id TEXT NOT NULL,
                content_type TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                PRIMARY KEY (chat_id, content_type)
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS admin_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT NOT NULL,
                admin_id TEXT NOT NULL,
                admin_name TEXT,
                action TEXT NOT NULL,
                target_id TEXT,
                details TEXT,
                created_at TEXT NOT NULL
            )
        """)

        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_admin_actions_chat_date
            ON admin_actions (chat_id, created_at)
        """)


# هشدارها

def add_warning(chat_id, user_id):
    with get_connection() as connection:
        connection.execute("""
            INSERT INTO warnings (chat_id, user_id, warning_count)
            VALUES (?, ?, 1)
            ON CONFLICT(chat_id, user_id)
            DO UPDATE SET warning_count = warning_count + 1
        """, (str(chat_id), str(user_id)))

        result = connection.execute("""
            SELECT warning_count FROM warnings
            WHERE chat_id = ? AND user_id = ?
        """, (str(chat_id), str(user_id))).fetchone()

    return result[0]


def get_warnings(chat_id, user_id):
    with get_connection() as connection:
        result = connection.execute("""
            SELECT warning_count FROM warnings
            WHERE chat_id = ? AND user_id = ?
        """, (str(chat_id), str(user_id))).fetchone()

    return result[0] if result else 0


def reset_warnings(chat_id, user_id):
    with get_connection() as connection:
        cursor = connection.execute("""
            DELETE FROM warnings
            WHERE chat_id = ? AND user_id = ?
        """, (str(chat_id), str(user_id)))

    return cursor.rowcount > 0


# تنظیمات کنترل محتوا

def get_content_setting(chat_id, content_type):
    with get_connection() as connection:
        result = connection.execute("""
            SELECT enabled FROM content_settings
            WHERE chat_id = ? AND content_type = ?
        """, (str(chat_id), content_type)).fetchone()

    return bool(result[0]) if result else True


def get_content_settings(chat_id):
    """وضعیت همه انواع محتوا را با یک Query برمی‌گرداند."""
    with get_connection() as connection:
        rows = connection.execute("""
            SELECT content_type, enabled
            FROM content_settings
            WHERE chat_id = ?
        """, (str(chat_id),)).fetchall()

    settings = {content_type: bool(enabled) for content_type, enabled in rows}
    return {
        content_type: settings.get(content_type, True)
        for content_type in CONTENT_TYPES
    }


def set_content_setting(chat_id, content_type, enabled):
    with get_connection() as connection:
        connection.execute("""
            INSERT INTO content_settings (chat_id, content_type, enabled)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id, content_type)
            DO UPDATE SET enabled = excluded.enabled
        """, (str(chat_id), content_type, int(enabled)))


# خوشامدگویی

def get_welcome_settings(chat_id):
    with get_connection() as connection:
        result = connection.execute("""
            SELECT welcome_text, enabled
            FROM welcome_settings
            WHERE chat_id = ?
        """, (str(chat_id),)).fetchone()

    if result:
        return result[0], bool(result[1])

    return DEFAULT_WELCOME, True


def set_welcome_text(chat_id, welcome_text):
    with get_connection() as connection:
        connection.execute("""
            INSERT INTO welcome_settings
            (chat_id, welcome_text, enabled)
            VALUES (?, ?, 1)
            ON CONFLICT(chat_id)
            DO UPDATE SET welcome_text = excluded.welcome_text
        """, (str(chat_id), welcome_text))


def set_welcome_status(chat_id, enabled):
    with get_connection() as connection:
        connection.execute("""
            INSERT INTO welcome_settings
            (chat_id, welcome_text, enabled)
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id)
            DO UPDATE SET enabled = excluded.enabled
        """, (str(chat_id), DEFAULT_WELCOME, int(enabled)))


def reset_welcome(chat_id):
    with get_connection() as connection:
        connection.execute("""
            DELETE FROM welcome_settings
            WHERE chat_id = ?
        """, (str(chat_id),))


def format_welcome(user, chat, welcome_text):
    name = getattr(user, "first_name", None) or "دوست جدید"
    username = getattr(user, "username", None) or "ندارد"
    group = getattr(chat, "title", None) or "گروه"

    return (
        welcome_text
        .replace("{name}", str(name))
        .replace("{username}", str(username))
        .replace("{group}", str(group))
    )


# فعالیت اعضا

def record_member_activity(chat_id, user, action):
    user_name = (
        getattr(user, "first_name", None)
        or getattr(user, "username", None)
        or "کاربر ناشناس"
    )
    created_at = datetime.now().astimezone().isoformat(timespec="seconds")

    with get_connection() as connection:
        connection.execute("""
            INSERT INTO member_activity
            (chat_id, user_id, user_name, action, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (str(chat_id), str(user.id), str(user_name), action, created_at))


def get_recent_activity(chat_id, limit=10):
    with get_connection() as connection:
        results = connection.execute("""
            SELECT user_id, user_name, action, created_at
            FROM member_activity
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (str(chat_id), limit)).fetchall()

    return results


def get_today_activity(chat_id):
    today = datetime.now().astimezone().date().isoformat()

    with get_connection() as connection:
        counts = connection.execute("""
            SELECT action, COUNT(*)
            FROM member_activity
            WHERE chat_id = ? AND substr(created_at, 1, 10) = ?
            GROUP BY action
        """, (str(chat_id), today)).fetchall()

        activities = connection.execute("""
            SELECT user_id, user_name, action, created_at
            FROM member_activity
            WHERE chat_id = ? AND substr(created_at, 1, 10) = ?
            ORDER BY id DESC
            LIMIT 10
        """, (str(chat_id), today)).fetchall()

    counts = dict(counts)
    return counts.get("join", 0), counts.get("leave", 0), activities


# گزارش اقدامات مدیران

def record_admin_action(chat_id, admin, action, target_id=None, details=None):
    admin_name = (
        getattr(admin, "first_name", None)
        or getattr(admin, "username", None)
        or "مدیر بدون نام"
    )
    created_at = datetime.now().astimezone().isoformat(timespec="seconds")

    with get_connection() as connection:
        connection.execute("""
            INSERT INTO admin_actions
            (chat_id, admin_id, admin_name, action, target_id, details, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            str(chat_id), str(admin.id), str(admin_name), action,
            str(target_id) if target_id is not None else None,
            details, created_at
        ))


def get_admin_stats(chat_id, period="all"):
    where = "chat_id = ?"
    params = [str(chat_id)]

    today = datetime.now().astimezone().date()
    if period == "today":
        where += " AND substr(created_at, 1, 10) = ?"
        params.append(today.isoformat())
    elif period == "week":
        start_date = (today - timedelta(days=6)).isoformat()
        where += " AND substr(created_at, 1, 10) >= ?"
        params.append(start_date)

    with get_connection() as connection:
        admins = connection.execute(f"""
            SELECT admin_id, admin_name, COUNT(*)
            FROM admin_actions
            WHERE {where}
            GROUP BY admin_id, admin_name
            ORDER BY COUNT(*) DESC
        """, params).fetchall()

        actions = connection.execute(f"""
            SELECT action, COUNT(*)
            FROM admin_actions
            WHERE {where}
            GROUP BY action
            ORDER BY COUNT(*) DESC
        """, params).fetchall()

        recent = connection.execute(f"""
            SELECT admin_name, action, target_id, details, created_at
            FROM admin_actions
            WHERE {where}
            ORDER BY id DESC
            LIMIT 10
        """, params).fetchall()

    return admins, actions, recent
