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

from customsitelogin import CustomSiteLogin, accounts, checkin, core, ui  # noqa: E402


class TestCustomSiteLoginV202(unittest.TestCase):
    def test_no_dian115_and_sehuatang_domains_include_net(self):
        self.assertEqual(CustomSiteLogin.plugin_version, "2.0.2")
        self.assertNotIn("dian115", core.SITES)
        self.assertIn("sehuatang", core.SITES)
        self.assertIn("chiphell", core.SITES)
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
        self.assertEqual(pkg["CustomSiteLogin"]["version"], "2.0.2")
        self.assertNotIn("颠影", pkg["CustomSiteLogin"]["description"])


if __name__ == "__main__":
    unittest.main()
