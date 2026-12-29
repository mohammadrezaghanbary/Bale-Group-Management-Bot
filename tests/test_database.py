import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

# این آزمون‌ها به اتصال واقعی بله نیاز ندارند.
os.environ.setdefault("BALE_BOT_TOKEN", "test-token")

try:
    import database
except ModuleNotFoundError as error:
    if error.name != "bale":
        raise
    import sys
    from types import ModuleType

    bale = ModuleType("bale")
    bale.Bot = lambda **kwargs: SimpleNamespace()
    sys.modules["bale"] = bale
    import database


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.db"
        self.db_patch = patch.object(database, "DB_NAME", self.db_path)
        self.db_patch.start()
        database.init_database()

    def tearDown(self):
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_warning_count_and_reset(self):
        self.assertEqual(database.add_warning("group", "user"), 1)
        self.assertEqual(database.add_warning("group", "user"), 2)
        self.assertEqual(database.get_warnings("group", "user"), 2)
        self.assertTrue(database.reset_warnings("group", "user"))
        self.assertEqual(database.get_warnings("group", "user"), 0)

    def test_welcome_settings_keep_custom_text_when_toggled(self):
        database.set_welcome_text("group", "Hello {name}")
        database.set_welcome_status("group", False)
        self.assertEqual(
            database.get_welcome_settings("group"),
            ("Hello {name}", False)
        )
        database.set_welcome_status("group", True)
        self.assertEqual(
            database.get_welcome_settings("group"),
            ("Hello {name}", True)
        )

    def test_member_activity_is_saved(self):
        user = SimpleNamespace(id=12, first_name="Test User", username=None)
        database.record_member_activity("group", user, "join")
        joins, leaves, recent = database.get_today_activity("group")
        self.assertEqual((joins, leaves), (1, 0))
        self.assertEqual(recent[0][0:3], ("12", "Test User", "join"))

    def test_admin_action_summary(self):
        admin = SimpleNamespace(id=7, first_name="Admin", username=None)
        database.record_admin_action("group", admin, "ban", "22")
        admins, actions, recent = database.get_admin_stats("group")
        self.assertEqual(admins[0][0:3], ("7", "Admin", 1))
        self.assertEqual(actions, [("ban", 1)])
        self.assertEqual(recent[0][0:3], ("Admin", "ban", "22"))

    def test_content_settings_use_defaults_and_saved_values(self):
        settings = database.get_content_settings("group")
        self.assertTrue(all(settings.values()))

        database.set_content_setting("group", "photo", False)
        settings = database.get_content_settings("group")
        self.assertFalse(settings["photo"])
        self.assertTrue(settings["video"])

    def test_database_initialization_keeps_existing_rows(self):
        database.add_warning("group", "user")
        database.init_database()
        self.assertEqual(database.get_warnings("group", "user"), 1)

    def test_connection_rolls_back_after_error(self):
        with self.assertRaises(RuntimeError):
            with database.get_connection() as connection:
                connection.execute(
                    "INSERT INTO warnings (chat_id, user_id, warning_count) VALUES (?, ?, ?)",
                    ("group", "rollback-user", 1)
                )
                raise RuntimeError("test rollback")

        self.assertEqual(database.get_warnings("group", "rollback-user"), 0)


if __name__ == "__main__":
    unittest.main()
