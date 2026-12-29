import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

os.environ.setdefault("BALE_BOT_TOKEN", "test-token")

try:
    import services
except ModuleNotFoundError as error:
    if error.name != "bale":
        raise
    import sys
    from types import ModuleType

    bale = ModuleType("bale")
    bale.Bot = lambda **kwargs: SimpleNamespace()
    sys.modules["bale"] = bale
    import services


class AdminCacheTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        services.clear_admin_cache()

    async def asyncTearDown(self):
        services.clear_admin_cache()

    async def test_cached_admin_list_avoids_repeated_api_calls(self):
        admins = [SimpleNamespace(user=SimpleNamespace(id=12))]

        with patch.object(
            services.bot,
            "get_chat_administrators",
            new_callable=AsyncMock,
            create=True
        ) as get_admins:
            get_admins.return_value = admins

            first = await services.get_cached_admin_ids("group")
            second = await services.get_cached_admin_ids("group")

        self.assertEqual(first, {"12"})
        self.assertEqual(second, {"12"})
        get_admins.assert_awaited_once_with("group")

    async def test_failed_lookup_is_briefly_cached_as_no_admins(self):
        with patch.object(
            services.bot,
            "get_chat_administrators",
            new_callable=AsyncMock,
            create=True
        ) as get_admins:
            get_admins.side_effect = RuntimeError("API unavailable")

            with self.assertLogs("services", level="WARNING"):
                first = await services.get_cached_admin_ids("group")
            second = await services.get_cached_admin_ids("group")

        self.assertEqual(first, set())
        self.assertEqual(second, set())
        get_admins.assert_awaited_once_with("group")

    async def test_direct_admin_check_always_requests_fresh_data(self):
        admins = [SimpleNamespace(user=SimpleNamespace(id=7))]

        with patch.object(
            services.bot,
            "get_chat_administrators",
            new_callable=AsyncMock,
            create=True
        ) as get_admins:
            get_admins.return_value = admins

            first = await services.get_admin_ids("group")
            second = await services.get_admin_ids("group")

        self.assertEqual(first, {"7"})
        self.assertEqual(second, {"7"})
        self.assertEqual(get_admins.await_count, 2)


if __name__ == "__main__":
    unittest.main()
