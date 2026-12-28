"""Regression tests for CustomSiteLogin v2.1.0 Xianbaoku check-in."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import MethodType
from unittest.mock import Mock, patch

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGINS_ROOT = REPO_ROOT / "plugins.v3"
if str(PLUGINS_ROOT) not in sys.path:
    sys.path.insert(0, str(PLUGINS_ROOT))

from customsitelogin import CustomSiteLogin, accounts, core, review, ui  # noqa: E402
from customsitelogin import xianbao as xb  # noqa: E402

NOW = datetime(2026, 12, 28, 10, 0, 0, tzinfo=core.TZ)


def cookie(value="private-test", **change):
    return dict(dict(name="session", domain="new.xianbao.fun", path="/", value=value), **change)


def candidate(value="private-test", age=0):
    return dict(label="MP CookieCloud", updated_at=(NOW - timedelta(minutes=age)).isoformat(),
                cookies=[cookie(value)])


class Session:
    def __init__(self, *ids, reply=None, center=""):
        self.ids = list(ids)
        self.reply = reply
        self.center = center
        self.cookies = Mock()
        self.headers, self.proxies, self.visits = {}, {}, []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def get(self, url, **options):
        assert url.startswith(xb.ORIGIN + "/") and options["allow_redirects"] is False
        path = url[len(xb.ORIGIN):]
        self.visits.append(path)
        if path == xb.META:
            uid = self.ids.pop(0)
            return Mock(status_code=200, content=f"window.__xb_uid={uid};".encode())
        if path == xb.CENTER:
            return Mock(status_code=200, content=self.center.encode())
        assert path == xb.SIGN
        if self.reply is None:
            raise TimeoutError("private-test")
        return Mock(status_code=200, json=lambda: self.reply)


class TestCustomSiteLoginXianbao(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = self.p = CustomSiteLogin.__new__(CustomSiteLogin)
        self.data = {}
        p.get_data = lambda key: self.data.get(key)
        p.save_data = self.data.__setitem__
        p.get_state = lambda: p._enabled
        p._private_path = lambda: Path(tmp.name) / "sources.json"
        p._enabled, p._generation, p._notify = True, 1, False
        p._now = lambda: NOW
        p._sites, p._uids = ["xianbao"], {}
        p._source_modes = {"xianbao": "mp"}
        p._proxies = {"xianbao": False}
        p._crons = {"xianbao": "27 9,21 * * *"}
        p._evening, p._daily_summary, p._keep_days = True, False, 0
        p._checkin_enabled = False
        p._source_specs = lambda site_id, **kw: (p._uids.get(site_id), [])
        p._refresh_cookiecloud_candidates = lambda site_id, now: ([], {"attempted": False, "found": False})

    def invoke(self, *sessions, verify=False):
        factory = Mock(side_effect=list(sessions))
        original = xb.run
        load = lambda site_id, specs, now: ([candidate(str(i)) for i in range(len(sessions))], [])
        with patch.object(self.p, "_load_site_candidates", side_effect=load), \
                patch.object(xb, "run", side_effect=lambda *a, **kw: original(*a, session_factory=factory, **kw)):
            return review.run_one(self.p, "xianbao", "", verify=verify, manual=not verify)

    def test_identity_conflicts_guests_and_challenges(self):
        self.assertEqual(xb.identity('window.xb_lp_user={"uid":42,"level":2};window.__xb_uid=42;'), ("42", ""))
        for value in ["window.__xb_uid=0;", "window.__xb_uid=1;window.__xb_uid=2;",
                      "<title>访问确认</title>", '{"uid":123}', "window.__xb_uid=23.1;"]:
            self.assertIsNone(xb.identity(value)[0])

    def test_cookie_scope_conflicts_and_manual_parse(self):
        def raw(*cookies):
            return core.snapshot_cookies({"cookie_data": {"one": list(cookies)}}, NOW, xb.DOMAINS, keep_duplicates=True)

        eligible = lambda items: [c for c in items if xb.eligible(c)]
        self.assertTrue(xb.session_key(eligible(raw(cookie(domain=".xianbao.fun")))))
        self.assertFalse(xb.session_key(eligible(raw(cookie(domain="xianbao.fun", hostOnly=True)))))
        self.assertFalse(xb.session_key(eligible(raw(cookie(domain="new.xianbao.fun.invalid")))))
        self.assertFalse(xb.session_key(eligible(raw(cookie(expirationDate=NOW.timestamp() - 1)))))
        self.assertFalse(xb.session_key(eligible(raw(cookie("a"), cookie("b")))))
        self.assertFalse(xb.session_key(eligible(raw(cookie(path="/other")))))
        # Manual cookie header parsing validates the session and rejects non-login cookies.
        parsed = accounts.parse_site_cookie("session=private-test", "xianbao")
        self.assertTrue(xb.session_key(parsed))
        with self.assertRaises(ValueError):
            accounts.parse_site_cookie("server_session_id=only-cache", "xianbao")

    def test_readonly_never_calls_sign_and_binds_verified_uid(self):
        guest = Session("0")
        self.assertFalse(self.invoke(guest, verify=True)["success"])
        self.assertFalse(self.p._uids)
        web = Session("42", center='<button class="Sign">签到</button>')
        self.assertTrue(self.invoke(web, verify=True)["success"])
        self.assertEqual(self.p._uids, {"xianbao": "42"})
        self.assertEqual(web.visits, [xb.META, xb.CENTER])
        self.assertNotIn("xianbao_submit_v1", self.data)
        self.assertNotIn("xianbao_success_v1", self.data)

    def test_multiple_logins_must_be_pinned(self):
        a, b = Session("100"), Session("200")
        result = self.invoke(a, b)
        self.assertEqual(result["data"]["error_type"], "uid_required")
        self.assertFalse(self.p._uids)
        self.assertNotIn(xb.SIGN, a.visits + b.visits)

    def test_manual_submission_uses_matching_uid_once(self):
        self.p._apply_site_credential("xianbao", "42", "", "mp")
        self.p._uids = {"xianbao": "42"}
        other = Session("101")
        web = Session("42", "42", reply=dict(code=0, msg="签到成功！获得 23 积分"))
        result = self.invoke(other, web)
        self.assertNotIn(xb.SIGN, other.visits)
        self.assertTrue(result["success"])
        self.assertEqual(web.visits.count(xb.SIGN), 1)
        self.assertEqual(result["data"]["reward_amount"], 23)
        self.assertTrue(self.invoke()["data"]["skipped"])
        self.assertEqual(self.data["xianbao_submit_v1"], {"42": NOW.date().isoformat()})
        self.assertNotIn("private-test", json.dumps(self.data))

    def test_account_changed_before_sign(self):
        web = Session("42", "43")
        result = self.invoke(web)
        self.assertFalse(result["success"])
        self.assertNotIn(xb.SIGN, web.visits)
        self.assertFalse(self.p._uids)

    def test_timeout_and_unknown_never_replay(self):
        web = Session("42", "42")
        result = self.invoke(web)
        self.assertEqual(result["data"]["error_type"], "Uncertain")
        self.assertNotIn("private-test", json.dumps(self.data))
        second = Session("42", "42")
        self.assertFalse(self.invoke(second)["success"])
        self.assertNotIn(xb.SIGN, second.visits)
        self.assertTrue(self.invoke(Session("42", center="<button>今日已签到</button>"), verify=True)["success"])
        self.assertTrue(self.invoke()["data"]["skipped"])

    def test_receipts_and_describe_block(self):
        self.assertEqual(xb.receipt({"code": 1, "msg": "您今天已经签到过了"}), ("already", None))
        self.assertEqual(xb.receipt({"code": "0", "msg": "签到成功，积分 + 42"}), ("signed", 42))
        self.assertEqual(xb.receipt({"code": 0, "msg": "签到成功，奖励积分：22"}), ("signed", 22))
        for msg in ["没有签到成功", "请勿重复签到", "昨天已签到", "签到失败", "未登录", "成功",
                    "签到积分 20", "今日未签到", "<html>访问确认</html>"]:
            self.assertNotIn(xb.receipt(dict(code=0, msg=msg))[0], ("already", "signed"))
        row = {"logged_in": True, "reward_confirmed": True, "reward_amount": 23, "checkin_status": "signed"}
        self.assertEqual(xb.describe(row), "签到成功")
        self.assertEqual(xb.block(row), "线报酷 · 签到成功 · +23 积分")
        self.assertTrue(xb.describe({"error_type": "Uncertain"}).startswith("已发起签到"))

    def test_manual_credentials_schedule_and_form(self):
        self.p._apply_site_credential("xianbao", "42", "session=private-test", "manual")
        self.p._source_modes["xianbao"] = "manual"
        self.p._uids = {"xianbao": "42"}
        self.p._source_specs = MethodType(CustomSiteLogin._source_specs, self.p)
        uid, specs = self.p._source_specs("xianbao")
        self.assertEqual(uid, "42")
        cands, errors = CustomSiteLogin._load_site_candidates(self.p, "xianbao", specs, NOW)
        self.assertEqual(errors, [])
        self.assertTrue(cands and xb.session_key(cands[0]["cookies"]))
        self.data["startup_catchup_v1"] = {"xianbao": NOW.date().isoformat()}
        jobs = self.p.get_service()
        self.assertIn("xianbao", [job["id"] for job in jobs])

        # Form exposes xianbao without enabling it by default for existing installs.
        self.p._sehuatang_accounts, self.p._notification_channel_ids = [], []
        self.p.notification_channel_options = lambda: []
        form, defaults = ui.form(self.p)
        form_str = str(form)
        self.assertIn("4 · 线报酷", form_str)
        self.assertIn("xianbao_source_mode", form_str)
        self.assertIn("xianbao_manual_cookie", form_str)
        self.assertEqual(defaults["xianbao_source_mode"], "mp")
        self.assertNotIn("xianbao", defaults["enabled_sites"])
        self.assertNotIn("private-test", form_str)
        row = {"site_id": "xianbao", "day": NOW.date().isoformat(), "logged_in": True,
               "reward_confirmed": True, "checkin_status": "already"}
        self.assertEqual(ui.state_of(row, NOW.date().isoformat()), ("success", "今日已签到"))

    def test_no_candidate_and_explicitly_disabled(self):
        self.assertEqual(self.invoke()["data"]["error_type"], "MissingCredential")
        self.p._sites = []
        self.assertFalse(self.p.run_site("xianbao")["success"])


if __name__ == "__main__":
    unittest.main()
