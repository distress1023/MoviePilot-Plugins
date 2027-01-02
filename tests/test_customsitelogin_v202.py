"""Regression tests for CustomSiteLogin v2.0.2 (upstream v2.0.1 popup + no dian115 + Sehuatang MP CookieCloud)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGINS_ROOT = REPO_ROOT / "plugins.v3"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

from customsitelogin import CustomSiteLogin, accounts, checkin, core, notification, retry, review, ui  # noqa: E402


class TestCustomSiteLoginV202(unittest.TestCase):
    def test_no_dian115_and_sehuatang_domains_include_net(self):
        self.assertEqual(CustomSiteLogin.plugin_version, "2.1.1")
        self.assertNotIn("dian115", core.SITES)
        self.assertIn("sehuatang", core.SITES)
        self.assertIn("chiphell", core.SITES)
        self.assertIn("xianbao", core.SITES)
        self.assertIn("sehuatang.net", core.SITES["sehuatang"]["domains"])
        self.assertIn("sehuatang.org", core.SITES["sehuatang"]["domains"])
        # Confirm v2.0.1 updated check-in routing helper exists
        self.assertTrue(hasattr(checkin, "done_today") and hasattr(checkin, "run_worker"))

    def test_sehuatang_mp_cookiecloud_account_add_update_delete_and_form(self):
        with tempfile.TemporaryDirectory() as td:
            priv = Path(td) / "sources.json"
            plugin = CustomSiteLogin.__new__(CustomSiteLogin)
            plugin._private_path = lambda: priv
            plugin._sehuatang_accounts = []
            plugin._uids = {}
            plugin._sites = ["sehuatang", "chiphell"]
            plugin._crons = {k: v["cron"] for k, v in core.SITES.items()}
            plugin._proxies = {k: v["proxy"] for k, v in core.SITES.items()}
            plugin._source_modes = {"chiphell": "mp"}
            plugin._notification_channel_ids = []
            plugin.get_data = lambda k: None
            plugin.notification_channel_options = lambda: []

            # Add MP CookieCloud account with blank ID -> auto-generates 'mp'
            aid, mode = plugin._apply_manual_account("", "主账号", "445073", "", "mp")
            self.assertEqual((aid, mode), ("mp", "mp"))
            saved = json.loads(priv.read_text(encoding="utf-8"))
            acct = saved["sites"]["sehuatang"]["accounts"][0]
            self.assertEqual(acct["sources"][0]["type"], "mp")

            # Update display name while keeping MP CookieCloud source
            plugin._update_manual_account("mp", name="新名字", uid="", cookie="", source_mode="")
            saved2 = json.loads(priv.read_text(encoding="utf-8"))
            self.assertEqual(saved2["sites"]["sehuatang"]["accounts"][0]["name"], "新名字")
            self.assertEqual(saved2["sites"]["sehuatang"]["accounts"][0]["sources"][0]["type"], "mp")

            # Form must expose MP CookieCloud option and must NOT mention dian115/颠影
            plugin._sehuatang_accounts = accounts.load_sehuatang_accounts(saved2)
            form, defaults = ui.form(plugin)
            form_str = str(form)
            self.assertIn("sehuatang_manual_source", form_str)
            self.assertIn("MP CookieCloud", form_str)
            self.assertNotIn("dian115", form_str)
            self.assertNotIn("颠影", form_str)
            self.assertEqual(defaults["sehuatang_manual_source"], "mp")

            # Delete account cleanly
            plugin._delete_manual_account("mp")
            saved3 = json.loads(priv.read_text(encoding="utf-8"))
            self.assertEqual(saved3["sites"]["sehuatang"]["accounts"], [])

    def test_package_manifest_matches_v202(self):
        pkg = json.loads((REPO_ROOT / "package.v3.json").read_text(encoding="utf-8"))
        self.assertEqual(pkg["CustomSiteLogin"]["version"], "2.1.1")
        self.assertIn("线报酷", pkg["CustomSiteLogin"]["description"])
        self.assertNotIn("颠影", pkg["CustomSiteLogin"]["description"])


    def test_evening_review_formats_sehuatang_and_multi_site_summary_without_typeerror(self):
        from datetime import datetime, timezone, timedelta

        tz = timezone(timedelta(hours=8))
        now = datetime(2026, 12, 27, 22, 30, 0, tzinfo=tz)
        store = {
            "chiphell_success_v1": {
                "day": "2026-12-27", "uid": "295080", "logged_in": True,
                "reward_confirmed": True, "reward_time": "2026-12-27 09:37:00",
                "evil": 1607, "balance_change": 1, "total": 1608,
            },
            "sehuatang_checkin_success_v1": {
                "day": "2026-12-27", "uid": "445073", "logged_in": True,
                "reward_confirmed": True, "reward_amount": 1,
                "checkin_confirmed": True, "checkin_reward_confirmed": True,
                "checkin_reward_amount": 2, "checkin_money_after": 120,
                "checkin_days": 15,
            },
            "sehuatang_account_u445073_checkin_success_v1": {
                "day": "2026-12-27", "uid": "445073", "logged_in": True,
                "reward_confirmed": True, "reward_amount": 1,
                "checkin_confirmed": True, "checkin_status": "already_signed",
                "checkin_money_after": 120,
            },
        }
        sent = []
        plugin = CustomSiteLogin.__new__(CustomSiteLogin)
        plugin._generation = 1
        plugin._sites = ["chiphell", "sehuatang"]
        plugin._uids = {"chiphell": "295080"}
        plugin._sehuatang_accounts = [
            {"id": "default", "name": "MP默认账号", "expected_uid": "445073", "enabled": True},
            {"id": "u445073", "name": "u445073", "expected_uid": "445073", "enabled": True},
        ]
        plugin._checkin_enabled = True
        plugin._evening = True
        plugin._notify = True
        plugin._daily_summary = True
        plugin.get_state = lambda: True
        plugin._now = lambda: now
        plugin.get_data = lambda k: store.get(k)
        plugin.save_data = lambda k, v: store.__setitem__(k, v)
        plugin._send_checkin_chat = lambda title, body, event_key=None: (sent.append((title, body, event_key)) or True)

        review.evening(plugin)
        self.assertEqual(len(sent), 1)
        title, body, event_key = sent[0]
        self.assertIn("3/3 完成", title)
        self.assertNotIn("复核异常", body)
        self.assertNotIn("TypeError", body)
        self.assertIn("MP默认账号（UID 445073）", body)
        self.assertIn("今日已签到", body)
        self.assertEqual(event_key, "daily_summary_2026-12-27")

        # Also verify format_multi_site_summary exists and formats cleanly
        m_title, m_body = notification.format_multi_site_summary("2026-12-27", ["block1", "block2"], "2026-12-27 22:30:00")
        self.assertIn("2026-12-27", m_title)
        self.assertIn("block1", m_body)


    def test_chiphell_stale_reward_waits_for_daytime_cron_instead_of_midnight_loop(self):
        from datetime import datetime, timezone, timedelta

        tz = timezone(timedelta(hours=8))
        stale_success = {
            "day": "2026-12-27", "uid": "295080", "logged_in": True,
            "reward_confirmed": True, "reward_time": "2026-12-27 09:37:00",
            "reward_amount": 1,
        }
        calls = []

        def make_plugin(now_dt):
            plugin = CustomSiteLogin.__new__(CustomSiteLogin)
            plugin._sites = ["chiphell"]
            plugin._uids = {"chiphell": "295080"}
            plugin._source_modes = {"chiphell": "mp"}
            plugin._crons = {"chiphell": "37 9,21 * * *"}
            plugin.get_state = lambda: True
            plugin._now = lambda: now_dt
            data = {
                "chiphell_success_v1": stale_success,
                "chiphell_balance_v1": {"day": "2027-01-01", "uid": "295080", "logged_in": True},
                "chiphell_last_v1": {"day": "2027-01-01", "uid": "295080", "logged_in": False},
                "chiphell_retry_v1": {"day": "2027-01-01", "uid": "295080", "attempts": 5, "status": "exhausted"},
            }
            plugin.get_data = lambda k: data.get(k)
            plugin.run_site = lambda site_id, **kw: (calls.append(site_id) or {"success": True, "data": {}})
            return plugin

        # At 00:00:05 on 2027-01-02 (stale reward from 6 days ago, before 09:37 cron): MUST NOT fire at midnight!
        p_midnight = make_plugin(datetime(2027, 1, 2, 0, 0, 5, tzinfo=tz))
        r_mid = p_midnight.retry_chiphell()
        self.assertTrue(r_mid["data"].get("skipped"))
        self.assertEqual(r_mid["data"].get("reason"), "waiting_schedule")
        self.assertEqual(calls, [])

        # plan_chiphell must not emit expired 2026-12-28 window for 2027-01-02
        plan = retry.plan_chiphell({}, datetime(2027, 1, 2, 0, 0, 5, tzinfo=tz), "295080", [stale_success])
        self.assertNotIn("reward_window_open_at", plan)

        # At 09:38:00 (after 09:37 daytime cron): allowed to proceed cleanly
        p_day = make_plugin(datetime(2027, 1, 2, 9, 38, 0, tzinfo=tz))
        p_day.retry_chiphell()
        self.assertEqual(calls, ["chiphell"])


if __name__ == "__main__":
    unittest.main()
