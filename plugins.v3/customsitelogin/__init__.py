"""One MoviePilot plugin for custom website login and per-site reward history."""
import json
import threading
import re
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from app.plugins import _PluginBase
from app.schemas.types import NotificationChannel, NotificationType
from app.sdk.services import NotificationHelper
from app.log import logger
from app.runtime.settings import get_runtime_setting
from app.foundation.crypto import CryptoJsUtils, HashUtils
from . import accounts, core, ui, checkin, retry, notification, daily, review
from fastapi import Body

_LOCKS = {key: threading.Lock() for key in core.SITES}
_ACCOUNT_LOCKS = {}
_STATE_LOCK = threading.RLock()


class CustomSiteLogin(_PluginBase):
    plugin_name = '站点自动签到'
    plugin_desc = '线报酷、色花堂、Chiphell 自动签到与每日奖励核验，支持色花堂新版签到弹窗、MP CookieCloud 与多账号管理、近 30 天日历及晚间查漏汇总。'
    plugin_version = '2.1.1'
    plugin_author = 'distress1023'
    author_url = 'https://github.com/distress1023/MoviePilot-Plugins'
    plugin_icon = 'https://raw.githubusercontent.com/distress1023/MoviePilot-Plugins/main/icons/customsitelogin.png'
    plugin_config_prefix = 'customsitelogin_'
    plugin_order = 99
    auth_level = 2

    def init_plugin(self, config=None):
        with _STATE_LOCK:
            self.stop_service()
            self._prepare_private_storage()
            config = dict(config or {})
            mac_key = str(config.pop('mac_key', '') or '').strip()
            mac_password = config.pop('mac_password', '') or ''
            manual_source = str(config.pop('sehuatang_manual_source', 'mp') or 'mp').strip().lower()
            manual_id = str(config.pop('sehuatang_manual_id', '') or '').strip()
            manual_name = str(config.pop('sehuatang_manual_name', '') or '').strip()
            manual_uid = str(config.pop('sehuatang_manual_uid', '') or '').strip()
            manual_cookie = str(config.pop('sehuatang_manual_cookie', '') or '').strip()
            site_credentials = {}
            for site_id in core.CLOUD_SITES:
                site_credentials[site_id] = {
                    'uid': str(config.pop(site_id + '_manual_uid', '') or '').strip(),
                    'cookie': str(config.pop(site_id + '_manual_cookie', '') or '').strip(),
                }
            account_edits = {}
            account_edit_fields_present = False
            for key in list(config):
                matched = re.fullmatch(
                    r'sehuatang_edit_([a-z][a-z0-9_-]{0,31})_'
                    r'(name|uid|cookie|source|delete|delete_confirm)', key)
                if not matched:
                    continue
                account_edit_fields_present = True
                account_id, field = matched.groups()
                raw = config.pop(key, '')
                account_edits.setdefault(account_id, {})[field] = (
                    raw is True or str(raw).strip().lower() in ('1', 'true', 'yes', 'on')
                    if field == 'delete' else str(raw or '').strip())
            self._pending_save_runs = []
            if mac_key or mac_password:
                try:
                    self._apply_local_source(mac_key, mac_password)
                    self.save_data('source_update_status_v1', {'success': True, 'message': '本机 CookieCloud 解密信息已验证并更新', 'at': core.display_time(self._now().isoformat())})
                except ValueError as exc:
                    self.save_data('source_update_status_v1', {'success': False, 'message': str(exc), 'at': core.display_time(self._now().isoformat())})
            if manual_id or manual_name or manual_uid or manual_cookie:
                try:
                    saved_id, saved_mode = self._apply_manual_account(
                        manual_id, manual_name, manual_uid, manual_cookie, manual_source)
                    mode_label = 'MP CookieCloud' if saved_mode == 'mp' else '手动 Cookie'
                    self.save_data('manual_account_update_status_v1', {
                        'success': True,
                        'message': f'色花堂账号 {saved_id}（{mode_label}）已安全写入私密配置',
                        'at': core.display_time(self._now().isoformat())})
                    self._pending_save_runs.append(('sehuatang_account', saved_id))
                except ValueError as exc:
                    self.save_data('manual_account_update_status_v1', {
                        'success': False, 'message': str(exc),
                        'at': core.display_time(self._now().isoformat())})
            for account_id, edit in account_edits.items():
                if not any(edit.values()):
                    continue
                try:
                    if edit.get('delete'):
                        self._delete_manual_account(account_id)
                        self.save_data('manual_account_update_status_v1', {
                            'success': True,
                            'message': '色花堂账号 ' + account_id +
                            ' 已删除；历史记录暂时保留，Cookie 已从私密配置移除',
                            'at': core.display_time(self._now().isoformat())})
                        continue
                    self._update_manual_account(
                        account_id, edit.get('name'), edit.get('uid'), edit.get('cookie'), edit.get('source'))
                    self.save_data('manual_account_update_status_v1', {
                        'success': True, 'message': '色花堂账号已更新；未填写的字段保持原值',
                        'at': core.display_time(self._now().isoformat())})
                    self._pending_save_runs.append(('sehuatang_account', account_id))
                except ValueError as exc:
                    self.save_data('manual_account_update_status_v1', {
                        'success': False, 'message': str(exc),
                        'at': core.display_time(self._now().isoformat())})
            for site_id, credential in site_credentials.items():
                if credential['uid'] or credential['cookie']:
                    try:
                        mode = config.get(site_id + '_source_mode', 'mp')
                        saved_uid = self._apply_site_credential(
                            site_id, credential['uid'], credential['cookie'], mode)
                        self.save_data(site_id + '_manual_update_status_v1', {
                            'success': True,
                            'message': core.SITES[site_id]['name'] +
                            (' 手动 Cookie 已保存；可在「查看数据 → Chiphell」读取 UID'
                             if mode == 'manual' and site_id == 'chiphell' and not saved_uid
                             else ' 手动 UID/Cookie 已写入私密配置' if mode == 'manual'
                             else ' UID 已保存，将使用 MP CookieCloud'),
                            'at': core.display_time(self._now().isoformat())})
                        if not (site_id == 'chiphell' and mode == 'manual' and not saved_uid):
                            self._pending_save_runs.append(('site', site_id))
                    except ValueError as exc:
                        self.save_data(site_id + '_manual_update_status_v1', {
                            'success': False, 'message': str(exc),
                            'at': core.display_time(self._now().isoformat())})
            transient_site_values = any(
                item['uid'] or item['cookie'] for item in site_credentials.values())
            if (mac_key or mac_password or manual_id or manual_name or manual_uid
                    or manual_cookie or transient_site_values or account_edit_fields_present
):
                # Never retain transient credential fields in public MP plugin config.
                self.update_config(config)
            self._evening = bool(config.get('evening_review', True))
            self._daily_summary = bool(config.get('daily_summary', True))
            try:
                self._keep_days = int(config.get('proof_keep_days', 30))
                if not 0 <= self._keep_days <= 3650:
                    raise ValueError
            except (TypeError, ValueError):
                self._keep_days = 30
            self._enabled = bool(config.get('enabled', False))
            self._notify = bool(config.get('notify', False))
            self._notification_channel_ids = notification.selected_ids(
                config.get('notification_channels', []))
            self._checkin_enabled = bool(config.get('sehuatang_checkin', False))
            self._source_modes = {
                key: config.get(key + '_source_mode', 'mp')
                for key in core.CLOUD_SITES
            }
            if any(value not in ('mp', 'manual') for value in self._source_modes.values()):
                raise ValueError('登录来源必须为 MP CookieCloud 或手动 Cookie')
            chosen = config.get('enabled_sites', [s for s in core.SITES if s != 'xianbao'])
            self._sites = [key for key in core.SITES if key in chosen]
            self._crons = {key: config.get(key + '_cron') or site['cron'] for key, site in core.SITES.items()}
            self._proxies = {key: bool(config.get(key + '_proxy', site['proxy'])) for key, site in core.SITES.items()}
            for value in self._crons.values():
                CronTrigger.from_crontab(value, timezone=core.TZ)
            self._uids = {}
            self._sehuatang_accounts = []
            self._sehuatang_accounts_error = ''
            private = self._private_path()
            if private.exists():
                data = json.loads(private.read_text())
                self._uids = {
                    key: str((data.get('sites', {}).get(key) or {}).get('expected_uid'))
                    for key in core.SITES
                    if str((data.get('sites', {}).get(key) or {}).get(
                        'expected_uid') or '').isdigit()
                    and str((data.get('sites', {}).get(key) or {}).get(
                        'expected_uid')) != '0'
                }
                try:
                    self._sehuatang_accounts = accounts.load_sehuatang_accounts(data)
                except ValueError as exc:
                    self._sehuatang_accounts_error = str(exc)
                if self._enabled:
                    self._migrate_once()

    def get_state(self):
        return self._enabled

    @staticmethod
    def _notification_configs():
        """Read enabled MP channels through the stable V3 service SDK."""
        return NotificationHelper().get_configs()

    def notification_channel_options(self):
        """Return names and stable IDs only; never expose channel credentials."""
        try:
            return notification.channel_options(self._notification_configs())
        except Exception as exc:
            logger.warning('读取 MoviePilot 通知渠道失败：' + type(exc).__name__)
            return []

    def _selected_notification_targets(self):
        try:
            targets, missing = notification.resolve_targets(
                self._notification_configs(), self._notification_channel_ids)
        except Exception as exc:
            logger.warning('解析 MoviePilot 通知渠道失败：' + type(exc).__name__)
            return [], list(self._notification_channel_ids)
        if missing:
            logger.warning('已选择的通知渠道当前不可用，已跳过：' + '、'.join(missing))
        return targets, missing

    def stop_service(self):
        with _STATE_LOCK:
            self._enabled = False
            self._generation = getattr(self, '_generation', 0) + 1
            self._chiphell_profile_result = None

    @staticmethod
    def _now():
        return datetime.now(core.TZ)

    def _migrate_once(self):
        if self.get_data('migration_v1'):
            return
        pending = {}
        for key, site in core.SITES.items():
            if not site.get('legacy'):
                continue
            for kind in ('last', 'success', 'balance', 'history'):
                dest = key + '_' + kind + '_v1'
                old = self.get_data(kind + '_v1', plugin_id=site['legacy'])
                if old is None:
                    continue
                if kind == 'history':
                    if not isinstance(old, list) or any(not isinstance(row, dict) for row in old):
                        raise ValueError('invalid legacy history')
                    value = [core.normalise(row) for row in old]
                else:
                    if not isinstance(old, dict):
                        raise ValueError('invalid legacy record')
                    value = core.normalise(old)
                existing = self.get_data(dest)
                if existing is not None and existing != value:
                    raise ValueError('migration destination conflict')
                pending[dest] = value
        for dest, value in pending.items():
            self.save_data(dest, value)
        self.save_data('migration_v1', {'completed_at': core.display_time(self._now().isoformat()), 'sites': list(core.SITES)})

    def _source_specs(self, site_id, *, profile_probe=False):
        mode = 'manual' if site_id == 'sehuatang' else self._source_modes.get(site_id, 'mp')
        private = self._private_path()
        data = json.loads(private.read_text()) if private.exists() else {}
        site_private = (data.get('sites', {}).get(site_id) or {})
        uid = str(site_private.get('expected_uid') or '').strip()
        valid_uid = uid.isdigit() and uid != '0' and uid == self._uids.get(site_id)
        if mode == 'manual':
            if not valid_uid and not (site_id == 'chiphell' and profile_probe):
                raise ValueError('manual source requires an account UID')
            cookie = str(site_private.get('manual_cookie') or '').strip()
            accounts.parse_site_cookie(cookie, site_id)
            sources = [{'label': core.SITES[site_id]['name'] + ' 手动 Cookie',
                        'manual_cookie': cookie}]
        elif get_runtime_setting('COOKIECLOUD_ENABLE_LOCAL'):
            sources = [{
                'label': 'MP 默认 CookieCloud 来源',
                'key': get_runtime_setting('COOKIECLOUD_KEY') or '',
                'password': get_runtime_setting('COOKIECLOUD_PASSWORD') or '',
            }]
        # MP CookieCloud contains browser cookies, not a portable UID field.
        # When no pin exists, the authenticated site response supplies the UID.
        else:
            sources = []  # Fetch through MoviePilot's configured remote CookieCloud.
        return uid if valid_uid else None, sources

    def _load_site_candidates(self, site_id, specs, now):
        cloud_specs = [spec for spec in specs if not spec.get('manual_cookie')]
        manual_specs = [spec for spec in specs if spec.get('manual_cookie')]
        candidates, errors = core.load_candidates(
            cloud_specs, Path(get_runtime_setting('COOKIE_PATH')), self._decrypt,
            now, core.SITES[site_id]['domains']) if cloud_specs else ([], [])
        for spec in manual_specs:
            try:
                candidates.append(accounts.manual_candidate(spec, now, site_id))
            except Exception as exc:
                errors.append({'source': spec['label'], 'reason': type(exc).__name__})
        candidates.sort(key=lambda row: core.stamp(row['updated_at']), reverse=True)
        return candidates, errors

    def _refresh_cookiecloud_candidates(self, site_id, now):
        """Download the latest MP CookieCloud snapshot once, without persisting secrets."""
        if self._source_modes.get(site_id) != 'mp':
            return [], {'attempted': False, 'found': False}
        try:
            if not all(get_runtime_setting(key) for key in ('COOKIECLOUD_KEY', 'COOKIECLOUD_PASSWORD')):
                return [], {'attempted': False, 'found': False, 'reason': 'cloud_not_configured'}
            if get_runtime_setting('COOKIECLOUD_ENABLE_LOCAL'):
                # Re-read with original scope and expiry; flattened headers lose this metadata.
                _, specs = self._source_specs(site_id)
                candidates, errors = self._load_site_candidates(site_id, specs, now)
                status = {'attempted': True, 'found': bool(candidates), 'kind': 'local_snapshot'}
                if errors:
                    status['reason'] = errors[0]['reason']
                return candidates, status
            if not get_runtime_setting('COOKIECLOUD_HOST'):
                return [], {'attempted': False, 'found': False, 'reason': 'cloud_not_configured'}
            try:
                from app.sdk._legacy.cookiecloud import CookieCloudHelper
            except ImportError:
                from app.helper.cookiecloud import CookieCloudHelper
            downloaded, _ = CookieCloudHelper().download()
            candidates = accounts.cookiecloud_candidates(
                downloaded, core.SITES[site_id]['domains'], site_id, now)
            logger.info('自定义网站自动登录 [{}]：已请求 MP CookieCloud 即时同步，{}'.format(
                core.SITES[site_id]['name'], '找到可用登录态' if candidates else '未找到可用登录态'))
            status = {'attempted': True, 'found': bool(candidates), 'kind': 'remote'}
            if not candidates:
                status['reason'] = ('MissingCredential' if site_id == 'xianbao' else 'chiphell_cloud_missing_auth' if site_id == 'chiphell' else 'dian_missing_portal_token') if downloaded else 'cloud_download_empty'
            return candidates, status
        except Exception as exc:
            logger.warning('自定义网站自动登录 [{}]：MP CookieCloud 即时同步未完成 {}'.format(
                core.SITES[site_id]['name'], type(exc).__name__))
            return [], {'attempted': True, 'found': False,
                        'error_type': type(exc).__name__}

    def _apply_local_source(self, key, password):
        """Validate a new local upload before replacing only the local source secret."""
        if not get_runtime_setting('COOKIECLOUD_ENABLE_LOCAL'):
            raise ValueError('MP 本地 CookieCloud 服务未启用')
        if key and not re.fullmatch(r'[a-zA-Z0-9]{5,128}', key):
            raise ValueError('KEY 格式不正确，请填写 CookieCloud 使用的完整 KEY')
        if key and key == get_runtime_setting('COOKIECLOUD_KEY'):
            raise ValueError('本机 KEY 不能与MP 默认 CookieCloud 来源共用')
        if not isinstance(password, str) or not password:
            raise ValueError('请同时填写本机 CookieCloud 的端对端加密密码')
        private = self._private_path()
        try:
            data = json.loads(private.read_text())
            key = key or data['mac']['key']
            if not re.fullmatch(r'[a-zA-Z0-9]{5,128}', key) or key == get_runtime_setting('COOKIECLOUD_KEY'):
                raise ValueError('invalid source key')
            path = Path(get_runtime_setting('COOKIE_PATH')) / (key + '.json')
            container = json.loads(path.read_text())
            payload = self._decrypt(container['encrypted'], key, password)
            if not isinstance(payload, dict) or not isinstance(payload.get('cookie_data'), dict):
                raise ValueError('invalid decrypted upload')
        except Exception:
            raise ValueError('新 KEY 或密码无法解开当前上传；请核对后在扩展中重新上传，再保存') from None
        data['mac'] = {'key': key, 'password': password}
        self._write_private(data)

    def _private_path(self):
        """Return MoviePilot's dedicated data path for this plugin instance."""
        return self.get_data_path() / 'sources.json'

    def _chiphell_cached_candidate(self, uid, now):
        if not uid:
            return None
        private = self._private_path()
        if not private.is_file():
            return None
        chiphell_config = (json.loads(private.read_text()).get('sites') or {}).get('chiphell') or {}
        saved = chiphell_config.get('cookiecloud_verified')
        if not isinstance(saved, dict) or saved.get('uid') != uid:
            return None
        updated_at = saved.get('updated_at')
        if core.display_time(updated_at) is None:
            return None
        cookies = core.snapshot_cookies({'cookie_data': {'chiphell': saved.get('cookies')}},
                                        now, core.SITES['chiphell']['domains'])
        if not core.cookies_complete(cookies, core.SITES['chiphell']['domains']):
            return None
        return {'label': 'Chiphell 上次验证通过的 CookieCloud 凭据',
                'updated_at': updated_at, 'cookies': cookies, 'from_cache': True}

    def _remember_chiphell_cookie(self, uid, candidate):
        expected = self._uids.get('chiphell')
        if not uid or expected and expected != uid:
            raise ValueError('authenticated UID differs from the pinned account')
        if candidate.get('from_cache'):
            return
        private = self._private_path()
        data = json.loads(private.read_text()) if private.is_file() else {}
        site = data.setdefault('sites', {}).setdefault('chiphell', {})
        if str(site.get('expected_uid') or '0') not in ('0', uid):
            raise ValueError('authenticated UID differs from the saved account')
        site['expected_uid'] = uid
        site['cookiecloud_verified'] = {
            'uid': uid, 'updated_at': candidate['updated_at'], 'cookies': candidate['cookies'],
        }
        self._write_private(data)
        self._uids['chiphell'] = uid

    def _check_chiphell_cookiecloud(self, candidates, uid, now, run, cancelled):
        """Verify the cached account first and try each distinct session at most once."""
        cached = self._chiphell_cached_candidate(uid, now)
        if cached:
            candidates.insert(0, cached)
        seen = set()

        def distinct(rows):
            output = []
            for row in rows:
                signature = frozenset(
                    (c['name'], c['value'], c['domain'].lstrip('.').lower(), c.get('path') or '/')
                    for c in row['cookies'])
                if signature not in seen:
                    seen.add(signature)
                    output.append(row)
            return output

        candidates = distinct(candidates)
        status = {'attempted': False, 'found': False}
        result = run(candidates)
        if not result.get('logged_in') and not cancelled():
            fresh, status = self._refresh_cookiecloud_candidates('chiphell', self._now())
            if fresh:
                fresh = distinct(fresh)
                if fresh:
                    retried = run(fresh)
                    retried['attempts'] = result['attempts'] + retried['attempts']
                    result, candidates = retried, fresh
                else:
                    status['reason'] = 'cloud_same_cookies'
        selected = result.pop('_candidate_index', None)
        return result, status, candidates[selected] if selected is not None else None

    def _read_chiphell_profile(self):
        """One explicit profile lookup. Never changes bindings, credentials, or task history."""
        site_id = 'chiphell'
        lock = _LOCKS[site_id]
        if not lock.acquire(blocking=False):
            return {'success': False, 'message': 'Chiphell 正在执行任务，请稍后再读取'}
        try:
            with _STATE_LOCK:
                generation = self._generation
                self._chiphell_profile_result = None
                mode = self._source_modes[site_id]
                use_proxy = self._proxies[site_id]
            cancelled = lambda: self._generation != generation
            proxy = get_runtime_setting('PROXY_HOST') if use_proxy else None
            if use_proxy and not proxy:
                display = {'ok': False, 'message': '已为 Chiphell 开启代理，但 MoviePilot 未配置代理地址'}
            else:
                try:
                    uid, specs = self._source_specs(site_id, profile_probe=True)
                    candidates, errors = self._load_site_candidates(site_id, specs, self._now())

                    def run(rows):
                        return core.check_chiphell_profile(rows, uid, should_stop=cancelled,
                                                          proxies={'http': proxy, 'https': proxy} if proxy else None)

                    if mode == 'mp':
                        result, refresh, _ = self._check_chiphell_cookiecloud(candidates, uid, self._now(), run, cancelled)
                    else:
                        result, refresh = run(candidates), {}
                    if result.get('logged_in'):
                        display = {'ok': True, 'message': f'已读取 UID：{result["uid"]}（{result["source_label"]}）'}
                    else:
                        display = {'ok': False, 'message': self._details(dict(result, source_errors=errors,
                                                                             cookiecloud_refresh=refresh))}
                        if display['message'] == '无额外错误':
                            display['message'] = '没有可用于访问个人主页的 Chiphell Cookie'
                except Exception:
                    display = {'ok': False, 'message': '无法读取 Chiphell 凭据，请先保存所选的 Cookie 来源'}
            with _STATE_LOCK:
                if cancelled():
                    return {'success': False, 'message': '设置已变更，请重新读取'}
                self._chiphell_profile_result = display
            return {'success': True, 'message': '', 'data': display}
        finally:
            lock.release()

    def _prepare_private_storage(self):
        """Set permissions and transparently migrate legacy sources.json if needed."""
        private = self._private_path()
        private.parent.mkdir(parents=True, exist_ok=True)
        private.parent.chmod(0o700)
        legacy = Path('/config/custom-site-login/sources.json')
        if not private.exists() and legacy.is_file():
            try:
                import shutil
                shutil.copy2(legacy, private)
                logger.info('自定义网站自动登录：已将原有私密凭据配置兼容迁移至插件专属目录')
            except Exception as exc:
                logger.warning('自定义网站自动登录：兼容迁移原有私密凭据失败：' + type(exc).__name__)
        if private.exists():
            private.chmod(0o600)

    def _write_private(self, data):
        private = self._private_path()
        private.parent.mkdir(parents=True, exist_ok=True)
        private.parent.chmod(0o700)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=private.parent, prefix='.source-', delete=False) as handle:
                temporary = Path(handle.name)
                os.chmod(handle.name, 0o600)
                json.dump(data, handle, ensure_ascii=False)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, private)
            private.chmod(0o600)
        except Exception:
            raise ValueError('凭据文件保存失败，原有配置未主动替换') from None
        finally:
            if temporary and temporary.exists():
                temporary.unlink()

    def _apply_manual_account(self, account_id, name, uid, cookie, source_mode='mp'):
        """Save or update one Sehuatang account supporting both MP CookieCloud and manual Cookie."""
        source_mode = str(source_mode or 'mp').strip().lower()
        if source_mode not in ('mp', 'manual'):
            source_mode = 'mp'
        uid = str(uid or '').strip()
        name = str(name or '').strip()
        cookie = str(cookie or '').strip()
        if not uid.isdigit() or uid == '0':
            raise ValueError('请填写正确的色花堂数字 UID')
        raw_id = str(account_id or '').strip().lower()
        if not raw_id:
            if source_mode == 'mp':
                raw_id = 'mp'
            else:
                slug = re.sub(r'[^a-z0-9_-]+', '', name.lower())
                raw_id = slug if (slug and accounts.ACCOUNT_ID.fullmatch(slug)) else ('u' + uid)
        elif not accounts.ACCOUNT_ID.fullmatch(raw_id):
            slug = re.sub(r'[^a-z0-9_-]+', '', raw_id)
            raw_id = slug if (slug and accounts.ACCOUNT_ID.fullmatch(slug)) else ('u' + uid)
        account_id = raw_id
        name = name or ('MP默认账号' if source_mode == 'mp' else account_id)
        if source_mode == 'manual':
            accounts.parse_manual_cookie(cookie)
            sources_entry = [{'type': 'manual', 'label': name + ' · 手动 Cookie', 'cookie': cookie}]
        else:
            sources_entry = [{'type': 'mp', 'label': name + ' · MP CookieCloud'}]
        try:
            private = self._private_path()
            data = json.loads(private.read_text()) if private.exists() else {}
        except Exception:
            raise ValueError('现有私密配置无法读取，未覆盖原文件') from None
        data.setdefault('mac', {'key': '', 'password': ''})
        site = data.setdefault('sites', {}).setdefault('sehuatang', {})
        configured = [item for item in (site.get('accounts') or []) if isinstance(item, dict)]
        replacement = {
            'id': account_id, 'name': name, 'expected_uid': uid,
            'enabled': True, 'sources': sources_entry,
        }
        updated = False
        for idx, item in enumerate(configured):
            if str(item.get('id') or '').strip().lower() == account_id:
                configured[idx] = replacement
                updated = True
                break
        if not updated:
            configured.append(replacement)
        site['accounts'] = configured
        accounts.load_sehuatang_accounts(data)
        self._write_private(data)
        return account_id, source_mode
    def _apply_site_credential(self, site_id, uid, cookie, mode):
        if site_id not in core.CLOUD_SITES:
            raise ValueError('不支持的手动登录站点')
        if mode not in ('mp', 'manual'):
            raise ValueError('登录来源必须为 MP CookieCloud 或手动 Cookie')
        uid = str(uid or '').strip()
        cookie = str(cookie or '').strip()
        if mode == 'manual' and site_id != 'chiphell' and (not uid.isdigit() or uid == '0'):
            raise ValueError('手动 Cookie 模式必须填写正确的数字 UID')
        if uid and (not uid.isdigit() or uid == '0'):
            raise ValueError('UID 留空可自动识别；手动填写时必须是正确的数字 UID')
        try:
            private = self._private_path()
            data = json.loads(private.read_text()) if private.exists() else {}
        except Exception:
            raise ValueError('现有私密配置无法读取，未覆盖原文件') from None
        data.setdefault('mac', {'key': '', 'password': ''})
        sites = data.setdefault('sites', {})
        site = sites.setdefault(site_id, {})
        if mode == 'manual':
            if site_id == 'chiphell' and not cookie:
                cookie = str(site.get('manual_cookie') or '')
            accounts.parse_site_cookie(cookie, site_id)
        if uid:
            if site_id == 'chiphell' and uid != str(site.get('expected_uid') or ''):
                site.pop('cookiecloud_verified', None)
            site['expected_uid'] = uid
        if mode == 'manual':
            site['manual_cookie'] = cookie
        self._write_private(data)
        return site.get('expected_uid')

    def _bind_discovered_uid(self, site_id, uid):
        """Persist an identity proven by the authenticated site response."""
        uid = str(uid or '').strip()
        if site_id not in core.CLOUD_SITES or not uid.isdigit() or uid == '0':
            raise ValueError('site did not return a valid UID')
        current = self._uids.get(site_id)
        if current:
            if current != uid:
                raise ValueError('authenticated UID differs from the pinned account')
            return False
        private = self._private_path()
        data = json.loads(private.read_text()) if private.exists() else {}
        data.setdefault('mac', {'key': '', 'password': ''})
        site = data.setdefault('sites', {}).setdefault(site_id, {})
        site['expected_uid'] = uid
        self._write_private(data)
        self._uids[site_id] = uid
        logger.info(core.SITES[site_id]['name'] + '：已从登录成功的站点响应自动绑定 UID ' + uid)
        return True

    def _update_manual_account(self, account_id, name='', uid='', cookie='', source_mode=''):
        """Update one saved Sehuatang account (supports both MP CookieCloud and manual Cookie)."""
        account_id = str(account_id or '').strip().lower()
        if not accounts.ACCOUNT_ID.fullmatch(account_id):
            raise ValueError('账号标识格式错误')
        try:
            data = json.loads(self._private_path().read_text())
            catalog = accounts.load_sehuatang_accounts(data)
        except Exception:
            raise ValueError('现有私密配置无法读取，未覆盖原文件') from None
        current = next((item for item in catalog if item['id'] == account_id), None)
        if current is None:
            raise ValueError('要编辑的色花堂账号不存在')
        if current.get('legacy') or not current.get('sources'):
            raise ValueError('该账号为旧版遗留配置，请重新添加')
        cur_src = current['sources'][0]
        cur_type = cur_src.get('type', 'manual')
        target_mode = str(source_mode or '').strip().lower() or cur_type
        if target_mode not in ('mp', 'manual'):
            target_mode = cur_type
        new_name = str(name or '').strip() or current['name']
        new_uid = str(uid or '').strip() or current['expected_uid']
        if not new_uid.isdigit() or new_uid == '0':
            raise ValueError('请填写正确的色花堂数字 UID')
        if target_mode == 'mp':
            new_sources = [{'type': 'mp', 'label': new_name + ' · MP CookieCloud'}]
        else:
            new_cookie = str(cookie or '').strip() or str(cur_src.get('cookie') or '')
            if not new_cookie:
                raise ValueError('切换为手动 Cookie 模式时必须填写完整 Cookie')
            accounts.parse_manual_cookie(new_cookie)
            new_sources = [{'type': 'manual', 'label': new_name + ' · 手动 Cookie', 'cookie': new_cookie}]
        replacement = {
            'id': account_id, 'name': new_name, 'expected_uid': new_uid,
            'enabled': current['enabled'], 'sources': new_sources,
        }
        site = data['sites']['sehuatang']
        configured = site.get('accounts') or []
        site['accounts'] = [
            replacement if isinstance(item, dict)
            and str(item.get('id') or '').lower() == account_id else item
            for item in configured
        ]
        accounts.load_sehuatang_accounts(data)
        self._write_private(data)
    def _delete_manual_account(self, account_id):
        """Remove one manual account and its Cookie; retain audit history."""
        account_id = str(account_id or '').strip().lower()
        if not accounts.ACCOUNT_ID.fullmatch(account_id):
            raise ValueError('账号标识格式错误')
        try:
            data = json.loads(self._private_path().read_text())
            catalog = accounts.load_sehuatang_accounts(data)
        except Exception:
            raise ValueError('现有私密配置无法读取，未删除账号') from None
        try:
            data = accounts.remove_sehuatang_account(data, account_id)
        except ValueError as exc:
            messages = {
                'account not found': '要删除的色花堂账号不存在',
                'legacy account cannot be removed here': '旧版默认账号不能在这里删除，请先迁移为手动账号',
                'invalid account list': '账号列表格式错误，未删除账号',
            }
            raise ValueError(messages.get(str(exc), '账号配置校验失败，未删除账号')) from None
        self._write_private(data)
        _ACCOUNT_LOCKS.pop(account_id, None)

    @staticmethod
    def _decrypt(encrypted, key, password):
        derived = str(HashUtils.md5(key + '-' + password))[:16].encode()
        return json.loads(CryptoJsUtils.decrypt(encrypted, derived).decode('utf-8'))

    @staticmethod
    def _account_state_key(account_id, kind):
        if account_id == 'default':
            return f'sehuatang_{kind}_v1'
        return f'sehuatang_account_{account_id}_{kind}_v1'

    @staticmethod
    def _account_lock(account_id):
        with _STATE_LOCK:
            return _ACCOUNT_LOCKS.setdefault(account_id, threading.Lock())

    def _account_catalog(self):
        private = self._private_path()
        if not private.exists():
            raise ValueError('private account configuration missing')
        data = json.loads(private.read_text())
        catalog = accounts.load_sehuatang_accounts(data)
        if not catalog:
            raise ValueError('no Sehuatang account configured')
        mp_key = str(get_runtime_setting('COOKIECLOUD_KEY') or '').strip()
        owners = {}
        for account in catalog:
            if account.get('legacy'):
                continue
            for source in account['sources']:
                if source['type'] == 'manual':
                    continue
                key = mp_key if source['type'] == 'mp' else source['key']
                if key and key in owners:
                    raise ValueError('CookieCloud source is shared by multiple accounts')
                if key:
                    owners[key] = account['id']
        return data, catalog

    def _legacy_sources(self, private):
        result = []
        secondary = private.get('mac') or {}
        if secondary.get('key') and secondary.get('password'):
            result.append(dict(secondary, label='备用 CookieCloud 来源'))
        result.append({
            'label': 'MP 默认 CookieCloud 来源',
            'key': get_runtime_setting('COOKIECLOUD_KEY') or '',
            'password': get_runtime_setting('COOKIECLOUD_PASSWORD') or '',
        })
        return result

    def _find_sehuatang_account(self, account_id):
        private, catalog = self._account_catalog()
        account = next((item for item in catalog if item['id'] == account_id), None)
        if account is None:
            raise ValueError('unknown Sehuatang account')
        if not account['enabled']:
            raise ValueError('Sehuatang account disabled')
        if account.get('legacy') or any(
                source.get('type') != 'manual' for source in account['sources']):
            raise ValueError('Sehuatang accounts require manual Cookie')
        specs = accounts.resolve_sources(
            account,
            mp_key=get_runtime_setting('COOKIECLOUD_KEY') or '',
            mp_password=get_runtime_setting('COOKIECLOUD_PASSWORD') or '',
            legacy_sources=self._legacy_sources(private),
        )
        if (any(not spec.get('manual_cookie') for spec in specs)
                and not get_runtime_setting('COOKIECLOUD_ENABLE_LOCAL')):
            raise ValueError('MoviePilot local CookieCloud is disabled')
        return account, specs

    def sehuatang_accounts(self):
        """List account metadata without keys, passwords or cookies."""
        try:
            _, catalog = self._account_catalog()
            data = []
            for account in catalog:
                row = accounts.public_account(account)
                row['last'] = core.normalise(self.get_data(
                    self._account_state_key(account['id'], 'last')))
                data.append(row)
            return {'success': True, 'data': data}
        except Exception as exc:
            return {'success': False, 'message': '账号配置不可用：' + type(exc).__name__, 'data': []}

    def _record_sehuatang_account(self, account_id, result, now):
        result = core.normalise(result)
        history_key = self._account_state_key(account_id, 'history')
        history = self.get_data(history_key) or []
        retained = []
        for row in history:
            try:
                if core.stamp(row['checked_at']) >= now - timedelta(days=180):
                    retained.append(core.normalise(row))
            except (ValueError, TypeError, KeyError):
                pass
        retained.append(result)
        self.save_data(history_key, retained[-240:])
        self.save_data(self._account_state_key(account_id, 'last'), result)
        if result.get('logged_in') and isinstance(result.get('money'), int):
            self.save_data(self._account_state_key(account_id, 'balance'), result)
        if result.get('reward_confirmed'):
            self.save_data(self._account_state_key(account_id, 'success'), result)
        if result.get('checkin_confirmed'):
            self.save_data(self._account_state_key(account_id, 'checkin_success'), result)

    def login_sehuatang_account(self, account_id: str):
        """Verify one configured account without CAPTCHA or check-in submission."""
        return self._run_sehuatang_account(account_id, submit_checkin=False)

    def _run_sehuatang_account(self, account_id: str, submit_checkin=False, notify=True,
                               *, manual=False, verify_only=False):
        """One lock per identity, including login failures and read-only recovery."""
        account_id = str(account_id or '').strip().lower()
        if not accounts.ACCOUNT_ID.fullmatch(account_id):
            return {'success': False, 'message': '账号标识格式错误'}
        if not self.get_state() or 'sehuatang' not in self._sites:
            return {'success': False, 'message': '站点未启用'}
        generation = self._generation
        cancelled = lambda: self._generation != generation
        lock = self._account_lock(account_id)
        if not lock.acquire(blocking=False):
            return {'success': False, 'message': '该账号已有任务正在执行'}
        try:
            now = self._now()
            today = now.date().isoformat()
            account, specs = self._find_sehuatang_account(account_id)
            uid = account['expected_uid']
            key = self._account_state_key(account_id, 'retry')
            state = retry.state_for(self.get_data(key), now, uid)
            existing = self.get_data(self._account_state_key(account_id, 'checkin_success'))
            submit = submit_checkin and self._checkin_enabled and not verify_only
            gate = retry.gate(state, now, uid)
            if submit and checkin.done_today(existing, now, uid):
                return {'success': True, 'data': dict(existing, skipped=True, reason='already_done')}
            if submit and (state.get('failure_kind') == 'quota' or gate == 'running'
                           or (not manual and gate not in ('ready', 'stale'))):
                return {'success': True, 'data': dict(skipped=True, reason=gate,
                                                     next_retry_at=state.get('next_retry_at'))}
            # An interrupted or uncertain submission must first be reconciled
            # without sending another write. Keep the previous attempt charged.
            recovery = submit and (gate == 'stale' or state.get('failure_kind') == 'verify')
            budget = None
            permit = None
            if submit and not recovery:
                if manual:
                    permit = dict(day=today, uid=uid, number=1, manual=True,
                                  id='manual-' + os.urandom(12).hex())
                else:
                    budget = retry.reserve(state, now, uid)
                    self.save_data(key, budget)
                    permit = retry.permit(budget)
            try:
                candidates, errors = self._load_site_candidates('sehuatang', specs, now)
                proxy = get_runtime_setting('PROXY_HOST') if self._proxies.get('sehuatang', True) else None
                if self._proxies.get('sehuatang', True) and not proxy:
                    raise ValueError('configured proxy missing')
                result = core.run_check(
                    'sehuatang', candidates, uid, now,
                    self.get_data(self._account_state_key(account_id, 'balance')),
                    should_stop=cancelled, clock=self._now,
                    proxies={'http': proxy, 'https': proxy} if proxy else None)
                result['source_errors'] = errors
                if not candidates:
                    result['error_type'] = 'MissingCredential'
                if (submit or verify_only) and result.get('logged_in') and not cancelled():
                    selected = next(c for c in candidates if c['label'] == result.get('source_label'))
                    try:
                        addition = checkin.run_worker(selected, uid, proxy, should_stop=cancelled,
                                                      read_only=verify_only or recovery, retry_permit=permit)
                    except Exception as exc:
                        addition = dict(day=today, uid=uid, checkin_status='failed',
                                        checkin_error_type=type(exc).__name__)
                    if addition.get('uid') != uid or addition.get('day') != today:
                        addition = dict(checkin_status='failed', checkin_error_type='AccountOrDayMismatch')
                    result.update({k: v for k, v in addition.items() if k.startswith('checkin_')})
                    if type(addition.get('checkin_money_after')) is int:
                        result['money'] = addition['checkin_money_after']
            except Exception as exc:
                result = dict(day=today, logged_in=False, reward_confirmed=False,
                              status='failed', error_type=type(exc).__name__)
            end = self._now()
            if cancelled() or end.date() != now.date() or result.get('day') != today:
                return {'success': False, 'message': '配置或日期已变更，本次已停止'}
            result.update(site_id='sehuatang', account_id=account_id, account_name=account['name'],
                          checked_at=end.isoformat(), checkin_requested=bool(submit or verify_only),
                          checkin_read_only=bool(verify_only or recovery))
            if submit or verify_only:
                result.setdefault('checkin_confirmed', False)
                result['checkin_manual'] = bool(manual)
                if not result['checkin_confirmed']:
                    result.setdefault('checkin_status', 'failed')
                    result['checkin_failure_reason'] = retry.failure_reason(result)
                if submit:
                    if recovery:
                        budget = state
                        if result.get('checkin_site_state') == 'unsigned':
                            result['checkin_failure_reason'] = '中断后已复核，今日未签到，等待下一轮'
                    if budget:
                        state = daily.next_attempt(budget, end, result)
                    elif manual:
                        # Manual checks do not spend or replenish automatic attempts.
                        if result['checkin_confirmed']:
                            state.update(status='done', next_retry_at=None, last_error='', failure_kind='')
                        elif daily.failure_kind(result) in daily.PAUSES:
                            state.update(status='blocked', next_retry_at=None,
                                         failure_kind=daily.failure_kind(result),
                                         last_error=result['checkin_failure_reason'])
                        elif not state['attempts']:
                            state.update(status='waiting', next_retry_at=(end + timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S'))
                    self.save_data(key, state)
                    result.update(checkin_retry_attempt=state['attempts'], checkin_retry_limit=retry.MAX_ATTEMPTS,
                                  checkin_next_retry_at=state.get('next_retry_at'), checkin_retry_status=state['status'])
            with _STATE_LOCK:
                if cancelled():
                    return {'success': False, 'message': '设置已变更'}
                self._record_sehuatang_account(account_id, result, end)
            if submit and notify:
                self._notify_sehuatang_batch([account], {account_id: {'data': result}})
            logger.info('色花堂 [' + account['name'] + '] ' + daily.health('sehuatang', result))
            ok = result.get('checkin_confirmed') if submit else result.get('logged_in')
            return {'success': bool(ok), 'data': core.normalise(result)}
        except Exception as exc:
            logger.warning('色花堂核验未完成：' + type(exc).__name__)
            return {'success': False, 'message': '账号不可用，请检查配置'}
        finally:
            lock.release()

    def _run_saved_credential(self, kind, target):
        if kind == 'sehuatang_account':
            return self._run_sehuatang_account(
                target, submit_checkin=bool(self._checkin_enabled), manual=True)
        if kind == 'site':
            return self.run_site(target)
        return {'success': False, 'message': '未知的保存后任务'}

    def sehuatang_account_status(self, account_id: str):
        account_id = str(account_id or '').strip().lower()
        try:
            _, catalog = self._account_catalog()
            account = next(item for item in catalog if item['id'] == account_id)
        except (ValueError, StopIteration, json.JSONDecodeError):
            return {'success': False, 'message': '未知账号'}
        history = [core.normalise(row) for row in
                   self.get_data(self._account_state_key(account_id, 'history')) or []]
        return {'success': True, 'data': {
            'account': accounts.public_account(account),
            'last': core.normalise(self.get_data(self._account_state_key(account_id, 'last'))),
            'daily': core.daily_history(history, 'sehuatang', account['expected_uid']),
            'history': history,
        }}

    def run_site(self, site_id: str, verify_only=False, notify=True):
        if site_id not in core.SITES:
            return {'success': False, 'message': '未知站点'}
        if site_id == 'xianbao':
            return self._run_xianbao(verify_only, notify)
        if site_id == 'sehuatang' and verify_only:
            return self.verify_sehuatang()
        if site_id == 'sehuatang':
            return self.run_sehuatang_accounts(notify_batch=notify)
        with _STATE_LOCK:
            if not self._enabled or site_id not in self._sites:
                return {'success': False, 'message': '插件或站点未启用'}
            if site_id == 'chiphell' and self._source_modes.get(site_id) == 'manual' and not self._uids.get(site_id):
                return {'success': False, 'message': '请先在查看数据中读取 Chiphell UID，再保存到插件设置'}
            generation = self._generation
        lock = _LOCKS[site_id]
        if not lock.acquire(blocking=False):
            return {'success': False, 'message': '该站点已有检查正在执行'}
        cancelled = lambda: not self._enabled or self._generation != generation
        site = core.SITES[site_id]
        budget = None
        try:
            success = self.get_data(site_id + '_success_v1')
            if core.done_today(success, self._now(), self._uids.get(site_id)) and not verify_only:
                with _STATE_LOCK:
                    if cancelled():
                        return {'success': False, 'message': '设置已变更，本次检查已停止'}
                    if notify:
                        self._notify_login(site_id, success)
                return {'success': True, 'data': {'site_id': site_id, 'skipped': True, 'message': '今日登录奖励已确认，跳过重复检查'}}
            if not verify_only:
                now = self._now()
                state = self.get_data(site_id + '_retry_v1') or {}
                if site_id=='chiphell':
                    planned=retry.plan_chiphell(state,now,self._uids.get(site_id),self._chiphell_reward_records())
                    if planned!=state:self.save_data('chiphell_retry_v1',planned)
                    state=planned
                decision = retry.gate(state, now, self._uids.get(site_id))
                if decision == 'stale':
                    state = retry.finish(state, now, False, '上次任务中断，保留已用次数并延后重试')
                    self.save_data(site_id + '_retry_v1', state)
                    decision = retry.gate(state, now, self._uids.get(site_id))
                if decision != 'ready':
                    return {'success': True, 'data': {'site_id':site_id, 'skipped':True, 'retry_state':decision, 'next_retry_at':state.get('next_retry_at'), 'attempts':state.get('attempts',0), 'message':'未到下次检查时间或今日已停止'}}
                budget = retry.reserve(state, now, self._uids.get(site_id))
                self.save_data(site_id + '_retry_v1', budget)
            uid, specs = self._source_specs(site_id)
            candidates, errors = self._load_site_candidates(site_id, specs, self._now())
            refresh_status = {'attempted': False, 'found': False}
            verified_candidate = None
            proxy = get_runtime_setting('PROXY_HOST') if self._proxies[site_id] else None
            if self._proxies[site_id] and not proxy:
                raise ValueError('configured proxy missing')

            def run(rows):
                return core.run_check(site_id, rows, uid, self._now(), self.get_data(site_id + '_balance_v1'),
                                      should_stop=cancelled, clock=self._now,
                                      proxies={'http': proxy, 'https': proxy} if proxy else None)

            if site_id == 'chiphell' and self._source_modes.get(site_id) == 'mp':
                result, refresh_status, verified_candidate = self._check_chiphell_cookiecloud(
                    candidates, uid, self._now(), run, cancelled)
            else:
                result = run(candidates)
                result.pop('_candidate_index', None)
            with _STATE_LOCK:
                if cancelled() or result.get('status') == 'cancelled':
                    return {'success': False, 'message': '设置已变更，本次检查已停止'}
                if verified_candidate is not None:
                    self._remember_chiphell_cookie(result['uid'], verified_candidate)
                    if budget is not None and not budget.get('uid'):
                        budget['uid'] = result['uid']
                result.update(site_id=site_id, source_errors=errors,
                              cookiecloud_refresh=refresh_status)
                if budget is not None:
                    self._finish_chiphell_attempt(budget, result, notify=notify)
                    budget = None
                result = core.normalise(result)
                self._record(site_id, result, self._now())
                if notify:
                    self._notify_login(site_id, result)
            logger.info(f'自定义网站自动登录 [{site["name"]}]：{self._result_text(result)}；检查时间={result["checked_at"]}；来源={result.get("source_label", "无有效来源")}；{site["currency"]}={result.get(site["balance_field"], "未知")}；奖励时间={result.get("reward_time") or "未确认"}')
            success = bool(result.get('reward_confirmed'))
            return {'success': success, 'data': result}
        except Exception as exc:
            with _STATE_LOCK:
                if cancelled():
                    return {'success': False, 'message': '设置已变更，本次检查已停止'}
                now = self._now()
                result = {'site_id': site_id, 'day': now.date().isoformat(), 'checked_at': core.display_time(now.isoformat()),
                          'logged_in': False, 'reward_confirmed': False, 'status': 'failed', 'error_type': type(exc).__name__}
                if budget is not None:
                    self._finish_chiphell_attempt(budget, result, notify=notify)
                self._record(site_id, result, now)
            logger.warning(f'自定义网站自动登录 [{site["name"]}]：检查未完成 {type(exc).__name__}')
            return {'success': False, 'message': '检查未完成：' + type(exc).__name__}
        finally:
            lock.release()











    def _run_xianbao(self, verify_only=False, notify=True):
        site = 'xianbao'
        with _STATE_LOCK:
            if not self._enabled or site not in self._sites:
                return {'success': False, 'message': '线报酷未启用'}
            generation = self._generation
            now = self._now()
            day = now.date().isoformat()
            expected = self._uids.get(site)
        if not _LOCKS[site].acquire(blocking=False):
            return {'success': False, 'message': '线报酷任务正在执行'}

        def stopped():
            return not self._enabled or self._generation != generation or self._now().date() != now.date()

        def authorize(uid, submit):
            with _STATE_LOCK:
                if stopped() or self._uids.get(site) != expected:
                    return 'cancelled'
                self._bind_discovered_uid(site, uid)
                # Persist before the mutating GET. A lost response must not trigger a second write.
                sent = self.get_data('xianbao_submit_v1') or {}
                if sent.get(uid) == day:
                    return 'pending'
                if not submit:
                    return 'verify'
                current = {k: v for k, v in sent.items() if v == day}
                current[uid] = day
                self.save_data('xianbao_submit_v1', current)
                if (self.get_data('xianbao_submit_v1') or {}).get(uid) != day:
                    return 'cancelled'
                return 'submit'

        try:
            previous = self.get_data('xianbao_success_v1')
            if not verify_only and expected and core.done_today(previous, now, expected):
                return {'success': True, 'data': dict(site_id=site, skipped=True, reason='already_done')}
            errors, refresh_status = [], {}
            try:
                uid, specs = self._source_specs(site)
                candidates, errors = self._load_site_candidates(site, specs, now)
                refresh_status = {'attempted': False, 'found': False}
                if self._source_modes.get(site) == 'mp' and not candidates:
                    fresh, refresh_status = self._refresh_cookiecloud_candidates(site, self._now())
                    if fresh:
                        candidates = fresh
                proxy = get_runtime_setting('PROXY_HOST') if self._proxies[site] else None
                if self._proxies[site] and not proxy:
                    raise ValueError('proxy unavailable')
                result = core.xianbao.run(candidates, uid, verify=verify_only, proxy=proxy,
                                          authorize=authorize, stopped=stopped)
            except Exception as exc:
                logger.warning('线报酷核验未完成 · ' + type(exc).__name__)
                result = dict(logged_in=False, reward_confirmed=False,
                              error_type='MissingCredential' if isinstance(exc, ValueError) else 'PageUnavailable')
            with _STATE_LOCK:
                if stopped() or result is None:
                    return {'success': False, 'message': '日期或配置已变化，任务已停止'}
                result.update(site_id=site, day=day, checked_at=self._now().isoformat(), read_only=verify_only)
                if errors:
                    result.setdefault('source_errors', errors)
                if refresh_status:
                    result.setdefault('cookiecloud_refresh', refresh_status)
                if result.get('logged_in') and core.done_today(previous, now, result.get('uid')):
                    result.update(reward_confirmed=True, checkin_status='already', error_type='')
                result = core.normalise(result)
                self._record(site, result, now)
                success = bool(result.get('reward_confirmed'))
                if self._notify and notify and not verify_only and (expected or result.get('logged_in')):
                    key = 'xianbao_notified_v1'
                    marker = dict(day=day, uid=self._uids.get(site), success=success)
                    if self.get_data(key) != marker:
                        try:
                            if self._send_checkin_chat('线报酷签到 · ' + day, core.xianbao.block(result)):
                                self.save_data(key, marker)
                        except Exception as exc:
                            logger.warning('线报酷通知未发送 · ' + type(exc).__name__)
                logger.info('自定义网站自动登录 [线报酷]：{}；检查时间={}；来源={}'.format(
                    core.xianbao.describe(result), result.get('checked_at'),
                    result.get('source_label', '无有效来源')))
                return dict(success=success or bool(verify_only and result.get('logged_in')), data=result)
        finally:
            _LOCKS[site].release()

    def _finish_chiphell_attempt(self, budget, result, notify=True):
        state = retry.finish_chiphell(budget, self._now(), result)
        self.save_data('chiphell_retry_v1', state)
        result.update(login_retry_attempt=state['attempts'], login_retry_limit=5, login_next_retry_at=state['next_retry_at'], login_retry_status=state['status'], login_retry_reason=state['last_reason'])
        if state.get('last_error'):
            result['login_failure_reason'] = state['last_error']
        if state.get('reward_window_estimate'):
            result.update(login_reward_window_estimate=state['reward_window_estimate'], login_reward_window_basis=state['reward_window_basis'])
        logger.info(f'Chiphell 第 {state["attempts"]}/5 次：' + state['last_reason'] + '；下次：' + (state['next_retry_at'] or '今日停止'))

    def _chiphell_reward_records(self):
        return [self.get_data('chiphell_' + kind + '_v1') for kind in ('success', 'balance', 'last')]

    def retry_chiphell(self):
        if not (self.get_state() and 'chiphell' in self._sites):
            return {'success': True, 'data': {'skipped': True, 'reason': 'disabled'}}
        if self._source_modes.get('chiphell') == 'manual' and not self._uids.get('chiphell'):
            return {'success': True, 'data': {'skipped': True, 'reason': 'missing_uid'}}
        now = self._now()
        state = self.get_data('chiphell_retry_v1') or {}
        uid = self._uids.get('chiphell')
        if core.done_today(self.get_data('chiphell_success_v1'), now, uid):
            return {'success': True, 'data': {'skipped': True, 'reason': 'already_done'}}
        if state.get('day') != now.date().isoformat() or state.get('uid') != uid:
            records = self._chiphell_reward_records()
            if not any(isinstance(row, dict) and row.get('uid') == uid and row.get('logged_in') for row in records):
                return {'success': True, 'data': {'skipped': True, 'reason': 'no_pending_retry'}}
            plan = retry.plan_chiphell(state, now, uid, records)
            today = now.date().isoformat()
            if plan.get('status') == 'waiting_window':
                return {'success': True, 'data': {'skipped': True, 'reason': 'waiting_window',
                                                  'next_retry_at': plan.get('next_retry_at')}}
            has_today_window = str(plan.get('reward_window_open_at') or '').startswith(today)
            if not has_today_window:
                cron_expr = (self._crons or {}).get('chiphell') or core.SITES['chiphell']['cron']
                try:
                    trigger = CronTrigger.from_crontab(cron_expr, timezone=core.TZ)
                    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
                    first_fire = trigger.get_next_fire_time(None, midnight - timedelta(microseconds=1))
                    if first_fire and now < first_fire:
                        return {'success': True, 'data': {'skipped': True, 'reason': 'waiting_schedule',
                                                          'next_retry_at': first_fire.strftime('%Y-%m-%d %H:%M:%S')}}
                except Exception:
                    pass
        response = self.run_site('chiphell')
        data = response.get('data') or {}
        if data.get('retry_state'):
            data['reason'] = data['retry_state']
        return response

    def _notify_chiphell_reward(self, result):
        now = self._now()
        uid = self._uids.get('chiphell')
        old = self.get_data('chiphell_reward_notified_v1') or {}
        if not (self._enabled and self._notify and core.done_today(result, now, uid)):
            return
        if old.get('day') == now.date().isoformat() and old.get('uid') == uid:
            return
        title, body = notification.format_chiphell_summary(now.date().isoformat(), uid, result, core.display_time(now.isoformat()))
        try:
            if self._send_checkin_chat(title, body):
                self.save_data('chiphell_reward_notified_v1', {'day': now.date().isoformat(), 'uid': uid, 'status': 'submitted', 'at': core.display_time(now.isoformat())})
        except Exception as exc:
            logger.warning('Chiphell 奖励通知未确认接收：' + type(exc).__name__)

    def retry_sehuatang(self):
        if not (self.get_state() and self._checkin_enabled and 'sehuatang' in self._sites):
            return {'success': True, 'data': {'skipped': True, 'reason': 'disabled'}}
        manual = [account for account in self._sehuatang_accounts
                  if account.get('enabled') and not account.get('legacy')]
        if manual:
            now = self._now()
            results = {}
            ran_any = False
            for account in manual:
                retry_key = self._account_state_key(account['id'], 'retry')
                state = self.get_data(retry_key) or {}
                if (state.get('day') != now.date().isoformat()
                        or state.get('uid') != account['expected_uid']):
                    results[account['id']] = {'success': True, 'data': {
                        'skipped': True, 'reason': 'no_pending_retry'}}
                    continue
                if checkin.done_today(
                        self.get_data(self._account_state_key(account['id'], 'checkin_success')),
                        now, account['expected_uid']):
                    results[account['id']] = {'success': True, 'data': {
                        'skipped': True, 'reason': 'already_done'}}
                    continue
                decision = retry.gate(state, now, account['expected_uid'])
                if decision not in ('ready', 'stale'):
                    results[account['id']] = {'success': True, 'data': {
                        'skipped': True, 'reason': decision,
                        'next_retry_at': state.get('next_retry_at')}}
                    continue
                ran_any = True
                results[account['id']] = self._run_sehuatang_account(
                    account['id'], submit_checkin=True, notify=False)
            if ran_any:
                self._notify_sehuatang_batch(manual, results)
            return {'success': all(row.get('success') for row in results.values()),
                    'data': results}
        return {'success': True, 'data': {'skipped': True, 'reason': 'no_accounts'}}

    def run_sehuatang_accounts(self, notify_batch=True):
        """Run every enabled manual account with random stagger while keeping state isolated."""
        if not (self.get_state() and 'sehuatang' in self._sites):
            return {'success': True, 'data': {'skipped': True, 'reason': 'disabled'}}
        configured = [account for account in self._sehuatang_accounts
                      if account.get('enabled') and not account.get('legacy')]
        if not configured:
            return {'success': True, 'data': {'skipped': True, 'reason': 'no_accounts'}}
        if self._checkin_enabled:
            configured = [a for a in configured if not checkin.done_today(
                self.get_data(self._account_state_key(a['id'], 'checkin_success')),
                self._now(), a['expected_uid'])]
        import random, time
        generation = self._generation
        results = {}
        for idx, account in enumerate(configured):
            if idx > 0:
                sleep_s = random.randint(300, 600)
                logger.info("色花堂多账号错峰签到：等待 {} 秒后执行账号 {}...".format(
                    sleep_s, account.get("name") or account.get("id")))
                for _ in range(sleep_s):
                    if self._generation != generation:
                        return {'success': False, 'message': '设置已变更，停止错峰任务'}
                    time.sleep(1)
            results[account['id']] = self._run_sehuatang_account(
                account['id'], submit_checkin=bool(self._checkin_enabled),
                notify=False)
        if notify_batch:
            self._notify_sehuatang_batch(configured, results)
        return {'success': all(row.get('success') for row in results.values()),
                'data': results}

    def retry_enabled_sites(self):
        """Single scheduler entry for all one-minute retry state machines."""
        results = {}
        if 'chiphell' in self._sites:
            results['chiphell'] = self.retry_chiphell()
        if self._checkin_enabled and 'sehuatang' in self._sites:
            results['sehuatang'] = self.retry_sehuatang()
        return {'success': all(row.get('success') for row in results.values()),
                'data': results}


    def verify_sehuatang(self):
        results = {a['id']: self._run_sehuatang_account(a['id'], verify_only=True, notify=False)
                   for a in self._sehuatang_accounts if a.get('enabled') and not a.get('legacy')}
        return {'success': all(r['success'] for r in results.values()), 'data': results}

    def run_all(self):
        results = {
            key: (self.run_sehuatang_accounts(notify_batch=False)
                  if key == 'sehuatang' else self.run_site(key, notify=False))
            for key in self._sites
        }
        self._notify_all_summary(results)
        return {'success': self._enabled and all(x['success'] for x in results.values()), 'data': results}

    def _record(self, site_id, result, now):
        prefix = site_id + '_'
        result = core.normalise(result)
        history = self.get_data(prefix + 'history_v1') or []
        retained = []
        for row in history:
            try:
                if core.stamp(row['checked_at']) >= now - timedelta(days=180):
                    retained.append(core.normalise(row))
            except (ValueError, TypeError, KeyError):
                pass
        retained.append(result)
        self.save_data(prefix + 'history_v1', retained[-240:])
        self.save_data(prefix + 'last_v1', result)
        if result.get('logged_in') and isinstance(result.get(core.SITES[site_id]['balance_field']), int):
            self.save_data(prefix + 'balance_v1', result)
        if result.get('reward_confirmed'):
            self.save_data(prefix + 'success_v1', result)
        if site_id == 'sehuatang' and result.get('checkin_confirmed'):
            self.save_data('sehuatang_checkin_success_v1', result)

    def _send_checkin_chat(self, title, body, event_key=None):
        """Submit to the chosen MP channel instances, or use normal MP broadcast."""
        if not self._notify:
            return False
        selected = list(getattr(self, '_notification_channel_ids', []))
        if not selected:
            self.post_message(
                mtype=NotificationType.SiteMessage, title=title, text=body)
            return True
        targets, _ = self._selected_notification_targets()
        if not targets:
            logger.warning('通知未发送：所选 MoviePilot 通知渠道均不存在、已停用或类型不受支持')
            return False
        for target in targets:
            channel = getattr(NotificationChannel, target['enum_name'])
            self.post_message(
                channel=channel, source=target['name'],
                mtype=NotificationType.SiteMessage, title=title, text=body, userid='@all')
        return True

    def _notify_sehuatang_batch(self, configured, results):
        if not self._enabled or not self._notify:
            return
        today = self._now().date().isoformat()
        blocks, updates = [], {}
        for account in configured:
            aid, uid = account['id'], account['expected_uid']
            row = (results.get(aid) or {}).get('data') or {}
            if (row.get('skipped') or row.get('day') != today
                    or row.get('uid') not in (None, '', uid)):
                continue
            ok = bool(row.get('checkin_confirmed' if self._checkin_enabled else 'reward_confirmed'))
            key = self._account_state_key(aid, 'checkin_notified')
            old = self.get_data(key) or {}
            if not daily.should_alert(old, today, uid, ok):
                continue
            recovery = ok and old.get('status') == 'failed' and old.get('uid') == uid
            name = ('已恢复 · ' if recovery else '') + account['name']
            blocks.append(notification.format_sehuatang_block(name, row))
            updates[key] = dict(day=today, uid=uid, status='success' if ok else 'failed')
        if blocks:
            title, body = notification.format_sehuatang_summary(today, blocks, core.display_time(self._now().isoformat()))
            try:
                if self._send_checkin_chat(title, body):
                    for key, value in updates.items():
                        self.save_data(key, value)
            except Exception as exc:
                logger.warning('色花堂通知未发送：' + type(exc).__name__)

    def _evening_review(self):
        review.evening(self)

    def _clean_proofs(self):
        if self.get_state():
            count = daily.clean_proofs(self._now(), self._keep_days)
            if count:
                logger.info(f'已清理 {count} 张过期签到凭证')

    def _account_action(self, site, aid, verify):
        try:
            outcome = review.run_one(self, site, aid, verify=verify, manual=not verify, notify=not verify)
            row = outcome.get('data') or {}
            message = outcome.get('message') or daily.health(site, row)
            if row.get('skipped'):
                message = ('今日已完成' if row.get('reason') == 'already_done' or row.get('reward_confirmed')
                           else row.get('message') or '本次未提交，请检查执行状态或今日限额')
        except Exception as exc:
            message = '执行未完成（' + type(exc).__name__ + '）'
        self._manual_run_notice = {'site_id': site, 'account_id': aid,
            'text': ('只读核验' if verify else '手动执行') + ' · ' + self._now().strftime('%H:%M:%S') + ' · ' + message}

    def _notify_all_summary(self, results):
        """Send one consolidated summary card across all enabled sites & accounts for run_all()."""
        if not (self._enabled and self._notify):
            return
        now = self._now()
        today = now.date().isoformat()
        now_str = core.display_time(now.isoformat())
        blocks = []
        pending_saves = []

        for site_id, resp in (results or {}).items():
            if not isinstance(resp, dict):
                continue
            if site_id == 'sehuatang':
                configured = [a for a in self._sehuatang_accounts
                              if a.get('enabled') and not a.get('legacy')]
                sub = resp.get('data') or {}
                if configured and isinstance(sub, dict) and not sub.get('site_id'):
                    for account in configured:
                        aid = str(account.get('id') or '')
                        uid = str(account.get('expected_uid') or '')
                        r_data = (sub.get(aid) or {}).get('data') or {}
                        if not r_data or r_data.get('skipped'):
                            continue
                        blocks.append(notification.format_sehuatang_block(account.get('name') or aid, r_data))
                        if r_data.get('checkin_confirmed') and r_data.get('uid') == uid and r_data.get('day') == today:
                            pending_saves.append((
                                self._account_state_key(aid, 'checkin_notified'),
                                {'day': today, 'uid': uid, 'status': 'queued_all', 'submitted_at': now_str},
                            ))
                    continue
                r_data = sub if isinstance(sub, dict) else {}
                if r_data and not r_data.get('skipped'):
                    blocks.append(notification.format_sehuatang_block('色花堂', r_data))
                    uid = self._uids.get('sehuatang')
                    if r_data.get('checkin_confirmed') and r_data.get('uid') == uid and r_data.get('day') == today:
                        pending_saves.append(('sehuatang_checkin_notified_v1', {
                            'day': today, 'uid': uid, 'status': 'submitted', 'at': now_str,
                        }))
            elif site_id == 'xianbao':
                row, _ = review.current(self, site_id, '', self._uids.get(site_id), now)
                if row:
                    blocks.append(core.xianbao.block(row))
            elif site_id == 'chiphell':
                r_data = resp.get('data') or {}
                if r_data.get('skipped'):
                    r_data = self.get_data('chiphell_success_v1') or self.get_data('chiphell_last_v1') or {}
                if r_data:
                    uid = r_data.get('uid') or self._uids.get('chiphell')
                    blocks.append(notification.format_chiphell_block(uid, r_data))
                    if r_data.get('logged_in') and uid and r_data.get('day') == today:
                        pending_saves.append(('chiphell_notified_v1', {
                            'day': today, 'uid': uid, 'submitted_at': now_str,
                            'status': 'submitted', 'reward_confirmed': bool(r_data.get('reward_confirmed')),
                        }))

        if not blocks:
            return
        title, body = notification.format_multi_site_summary(today, blocks, now_str)
        try:
            if not self._send_checkin_chat(title, body):
                return
            for key, payload in pending_saves:
                self.save_data(key, payload)
            logger.info('自定义网站自动登录：已发送全站点汇总通知（共 {} 个账号/站点）'.format(len(blocks)))
        except Exception as exc:
            logger.warning('全站点汇总通知提交失败：' + type(exc).__name__)

    def _notify_login(self, site_id, result):
        """Submit once per Beijing day/account to the existing notification route."""
        if site_id == 'sehuatang':
            return
        if not self._enabled or not self._notify:
            return
        now = self._now()
        uid = self._uids.get(site_id)
        if not result or result.get('day') != now.date().isoformat():
            return
        if not result.get('logged_in'):
            alert = site_id + '_alert_v3'
            if (self.get_data(alert) or {}).get('day') != result['day']:
                if self._send_checkin_chat(core.SITES[site_id]['name'] + ' 登录异常', daily.health(site_id, result)):
                    self.save_data(alert, {'day': result['day']})
            return
        if not uid or result.get('uid') != uid:
            return
        key = site_id + '_notified_v1'
        old = self.get_data(key) or {}
        if (old.get('day'), old.get('uid')) == (result['day'], uid):
            if site_id == 'chiphell' and result.get('reward_confirmed') and not old.get('reward_confirmed'):
                self._notify_chiphell_reward(result)
            return
        spec = core.SITES[site_id]
        row = core.normalise(result)
        now_str = core.display_time(now.isoformat())
        if site_id == 'chiphell':
            title, body = notification.format_chiphell_summary(result['day'], uid, row, now_str)
        else:
            title = '【自定义网站登录成功】' + spec['name']
            body = notification.format_chiphell_block(uid, row)
        try:
            if not self._send_checkin_chat(title, body):
                return
            self.save_data(key, {'day': result['day'], 'uid': uid,
                                 'submitted_at': now_str, 'status': 'submitted', 'reward_confirmed': bool(result.get('reward_confirmed'))})
            logger.info(f'自定义网站自动登录 [{spec["name"]}]：已向通知渠道提交今日登录成功通知')
        except Exception as exc:
            logger.warning(f'自定义网站自动登录 [{spec["name"]}]：通知提交失败 {type(exc).__name__}，登录记录已保留')

    def get_service(self):
        if not self.get_state():
            return []
        jobs = []
        if self._evening or (self._notify and self._daily_summary):
            jobs.append({'id': 'evening_review', 'name': '晚间查漏与每日汇总',
                         'trigger': CronTrigger.from_crontab('30 22 * * *', timezone=core.TZ),
                         'func': self._evening_review})
        if self._keep_days:
            jobs.append({'id': 'clean_proofs', 'name': '清理过期签到凭证',
                         'trigger': CronTrigger.from_crontab('15 3 * * *', timezone=core.TZ),
                         'func': self._clean_proofs})
        scheduled_sites = []
        for key in self._sites:
            if key == 'chiphell' and self._source_modes.get(key) == 'manual' and not self._uids.get(key):
                continue
            if key == 'sehuatang' and not any(a.get('enabled') and not a.get('legacy')
                                              for a in self._sehuatang_accounts):
                continue
            job = {'id': key, 'name': core.SITES[key]['name'] + ' 自动登录与奖励检查',
                   'trigger': CronTrigger.from_crontab(self._crons[key], timezone=core.TZ)}
            if key == 'sehuatang':
                job['func'] = self.run_sehuatang_accounts
            else:
                job.update(func=self.run_site, func_kwargs={'site_id': key})
            jobs.append(job)
            scheduled_sites.append(key)
        now = self._now()
        today = now.date().isoformat()
        catchup = self.get_data('startup_catchup_v1') or {}
        catchup_changed = False
        for index, key in enumerate(scheduled_sites):
            if catchup.get(key) == today or self._site_ran_today(key, today):
                continue
            trigger = CronTrigger.from_crontab(self._crons[key], timezone=core.TZ)
            midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
            first_fire = trigger.get_next_fire_time(
                None, midnight - timedelta(microseconds=1))
            if not first_fire or first_fire > now:
                continue
            job = {
                'id': 'startup_catchup_' + key,
                'name': core.SITES[key]['name'] + ' 当天首次启动补跑',
                'trigger': DateTrigger(run_date=now + timedelta(seconds=10 + index * 3)),
            }
            if key == 'sehuatang':
                job['func'] = self.run_sehuatang_accounts
            else:
                job.update(func=self.run_site, func_kwargs={'site_id': key})
            jobs.append(job)
            catchup[key] = today
            catchup_changed = True
        if catchup_changed:
            self.save_data('startup_catchup_v1', catchup)
        if ('chiphell' in scheduled_sites
                or (self._checkin_enabled and 'sehuatang' in self._sites)):
            jobs.append({
                'id': 'site_retry_checks',
                'name': '站点失败与奖励重试检查',
                'trigger': CronTrigger.from_crontab('* * * * *', timezone=core.TZ),
                'func': self.retry_enabled_sites,
            })
        pending = list(getattr(self, '_pending_save_runs', []))
        self._pending_save_runs = []
        for index, (kind, target) in enumerate(pending):
            jobs.append({
                'id': f'after_save_{index}_{target}',
                'name': '保存后立即执行 · ' + target,
                'trigger': DateTrigger(run_date=self._now() + timedelta(seconds=5)),
                'func': self._run_saved_credential,
                'func_kwargs': {'kind': kind, 'target': target},
            })
        return jobs

    def _site_ran_today(self, site_id, today):
        """Whether every configured identity has at least one record today."""
        if site_id == 'sehuatang':
            configured = [account for account in self._sehuatang_accounts
                          if account.get('enabled') and not account.get('legacy')]
            if configured:
                return core.all_histories_ran_today((
                    self.get_data(self._account_state_key(account['id'], 'history')) or []
                    for account in configured), today)
        return any(row.get('day') == today for row in (
            self.get_data(site_id + '_history_v1') or []))

    def get_api(self):
        return [{'path':'/accounts/sehuatang','endpoint':self.sehuatang_accounts,'methods':['GET'],'auth':'apikey','summary':'列出已配置的色花堂账号，不返回 CookieCloud 凭据'},
                {'path':'/login/sehuatang/{account_id}','endpoint':self.login_sehuatang_account,'methods':['POST'],'auth':'apikey','summary':'核验指定色花堂账号登录与每日登录奖励，不提交验证码签到'},
                {'path':'/status/sehuatang/{account_id}','endpoint':self.sehuatang_account_status,'methods':['GET'],'auth':'apikey','summary':'读取指定色花堂账号的独立登录历史'},
                {'path':'/retry/chiphell','endpoint':self.retry_chiphell,'methods':['POST'],'auth':'apikey','summary':'按持久冷却与5次上限检查 Chiphell 登录及奖励'},
                {'path':'/retry/sehuatang','endpoint':self.retry_sehuatang,'methods':['POST'],'auth':'apikey','summary':'按持久冷却与5次上限检查待重试任务'},
                {'path': '/verify/sehuatang', 'endpoint': self.verify_sehuatang, 'methods':['POST'], 'auth':'apikey', 'summary':'只读核验色花堂签到，禁止请求或提交验证码'},
                {'path': '/run', 'endpoint': self.run_all, 'methods': ['POST'], 'auth': 'apikey', 'summary': '检查所有已启用站点'},
                {'path': '/run/{site_id}', 'endpoint': self.run_site, 'methods': ['POST'], 'auth': 'apikey', 'summary': '检查指定站点'},
                {'path': '/view', 'endpoint': self.set_view, 'methods': ['POST'], 'auth': 'bear', 'summary': '切换站点、日志视图与筛选'},
                {'path': '/status', 'endpoint': self.status, 'methods': ['GET'], 'auth': 'apikey', 'summary': '读取分站点历史'}]

    def status(self):
        sites = []
        for key, spec in core.SITES.items():
            sites.append({'id': key, 'name': spec['name'], 'enabled': self._enabled and key in self._sites,
                          'currency': spec['currency'], 'daily': core.daily_history(self.get_data(key + '_history_v1') or [], key, self._uids.get(key)), 'notification': self.get_data(key + '_notified_v1'), 'last': core.normalise(self.get_data(key + '_last_v1')),
                          'history': [core.normalise(row) for row in self.get_data(key + '_history_v1') or []]})
        return {'success': True, 'data': {'timezone': 'Asia/Shanghai', 'sites': sites}}

    @staticmethod
    def _result_text(row):
        if row and row.get('site_id') == 'xianbao':
            return core.xianbao.describe(row)
        if row.get('reward_confirmed'):
            return '登录奖励已确认 +1'
        if row.get('logged_in'):
            return '已登录，奖励未确认'
        return '登录失败' if row else '尚未执行'

    def source_health(self):
        """Local read/decrypt diagnostics, never returns keys, passwords or cookies."""
        try:
            specs = [{'id': 'primary', 'key': get_runtime_setting('COOKIECLOUD_KEY') or '',
                      'password': get_runtime_setting('COOKIECLOUD_PASSWORD') or ''}]
            if not get_runtime_setting('COOKIECLOUD_ENABLE_LOCAL') and get_runtime_setting('COOKIECLOUD_HOST'):
                configured = bool(specs[0]['key'] and specs[0]['password'])
                return [{'id': 'primary', 'configured': configured, 'decrypted': False,
                         'remote': True, 'message': '远程来源 · 执行时读取' if configured else '远程来源凭据未配置'}]
        except Exception:
            specs = [{'id': 'primary', 'key': '', 'password': ''}]
        results = []
        for spec in specs:
            row = {'id': spec['id'], 'configured': bool(spec.get('key') and spec.get('password')),
                   'decrypted': False, 'uploaded_at': None, 'snapshot_at': None, 'message': '尚未配置'}
            if row['configured']:
                try:
                    key = spec['key']
                    if not re.fullmatch(r'[a-zA-Z0-9]{5,128}', key):
                        raise ValueError('invalid key')
                    path = Path(get_runtime_setting('COOKIE_PATH')) / (key + '.json')
                    if not path.exists():
                        row['message'] = '已配置，尚未收到上传'
                    else:
                        row['uploaded_at'] = datetime.fromtimestamp(path.stat().st_mtime, core.TZ).strftime('%Y-%m-%d %H:%M:%S')
                        envelope = json.loads(path.read_text())
                        data = self._decrypt(envelope['encrypted'], key, spec['password'])
                        if not isinstance(data, dict) or not isinstance(data.get('cookie_data'), dict):
                            raise ValueError('invalid upload')
                        site_cookies = {}
                        for site_id in ('chiphell', 'xianbao'):
                            domains = core.SITES[site_id]['domains']
                            cookies = core.snapshot_cookies(data, self._now(), domains,
                                                            keep_duplicates=(site_id == 'xianbao'))
                            if site_id == 'xianbao':
                                cookies = [c for c in cookies if core.xianbao.eligible(c)]
                            site_cookies[site_id] = {
                                'count': len(cookies),
                                'complete': core.cookies_complete(cookies, domains),
                            }
                        row.update(decrypted=True, message='已接入 · 解密正常',
                                   snapshot_at=core.display_time(data.get('update_time')),
                                   site_cookies=site_cookies)
                except Exception:
                    row['message'] = '上传存在，解密失败；请核对这份来源的 KEY / 密码' if row['uploaded_at'] else '来源读取失败，请核对配置'
            results.append(row)
        return results

    def view_state(self):
        raw = self.get_data('view_v1') or {}
        state = {'site_id': '', 'account_id': '', 'section': 'overview', 'days': 7,
                 'status': 'all', 'page': 1, 'day': '', 'record_id': ''}
        if isinstance(raw, dict):
            state.update({key: raw[key] for key in state if key in raw})
        if state['site_id'] not in core.SITES:
            state.update(site_id='', account_id='', section='overview')
        if state['account_id'] and not accounts.ACCOUNT_ID.fullmatch(state['account_id']):
            state['account_id'] = ''
        if state['section'] not in ['overview', 'daily', 'runs']:
            state['section'] = 'overview'
        if not state['site_id']:
            state['section'] = 'overview'
        if state['status'] not in ['all', 'success', 'failed', 'unconfirmed']:
            state['status'] = 'all'
        if state['days'] not in [0, 7, 30]:
            state['days'] = 7
        try:
            state['page'] = min(9999, max(1, int(state['page'])))
        except (TypeError, ValueError):
            state['page'] = 1
        return state

    def set_view(self, selection: dict = Body(...)):
        if not isinstance(selection, dict):
            return {'success': False, 'message': '视图参数格式错误', 'data': None}
        state = self.view_state()
        for key in state:
            if key in selection:
                state[key] = selection[key]
        if any(not isinstance(state[k],str) for k in
               ['site_id','account_id','section','status','day','record_id']):
            return {'success': False, 'message': '视图标识格式错误', 'data': None}
        if (state['site_id'] and state['site_id'] not in core.SITES) or state['section'] not in ['overview', 'daily', 'runs']:
            return {'success': False, 'message': '未知站点或视图', 'data': None}
        if state['status'] not in ['all', 'success', 'failed', 'unconfirmed'] or state['days'] not in [0, 7, 30]:
            return {'success': False, 'message': '未知筛选条件', 'data': None}
        if not isinstance(state['record_id'], str) or (state['record_id'] and not re.fullmatch(r'[0-9a-f]{16}', state['record_id'])):
            return {'success': False, 'message': '记录标识格式错误', 'data': None}
        try:
            if state['day']:
                datetime.strptime(state['day'], '%Y-%m-%d')
            state['page'] = min(9999, max(1, int(state['page'])))
        except (TypeError, ValueError):
            return {'success': False, 'message': '日期或页码格式错误', 'data': None}
        if not state['site_id'] or state['section'] == 'overview':
            state.update(site_id='', account_id='', section='overview')
        with _STATE_LOCK:
            self.save_data('view_v1', state)
        if state['site_id'] == 'chiphell' and selection.get('action') == 'read_chiphell_profile':
            return self._read_chiphell_profile()
        if selection.get('action') in ('run_account', 'verify_account'):
            site, aid = state['site_id'], state['account_id']
            if (not self.get_state() or selection.get('site_id') != site or selection.get('account_id') != aid
                    or not any((s, a) == (site, aid) for s, a, _, _ in review.targets(self))):
                return {'success': False, 'message': '请选择已启用的账号'}
            self._manual_run_notice = {'site_id': site, 'account_id': aid, 'text': '正在执行，稍后刷新查看结果'}
            threading.Thread(target=self._account_action,
                             args=(site, aid, selection['action'] == 'verify_account'), daemon=True).start()
            return {'success': True, 'message': '已提交单账号任务', 'data': state}
        if state['site_id'] in core.SITES and selection.get('action') == 'run_site_now':
            target_site = state['site_id']
            threading.Thread(
                target=self.run_site,
                args=(target_site,),
                kwargs={'verify_only': False},
                daemon=True,
            ).start()
            self._manual_run_notice = {
                'site_id': target_site,
                'text': f'已提交后台执行（{self._now().strftime("%H:%M:%S")}），稍后刷新查看结果',
            }
            return {'success': True, 'message': '已提交后台执行', 'data': state}
        return {'success': True, 'message': '', 'data': state}

    def get_form(self):
        return ui.form(self)

    def get_page(self):
        return ui.page(self)

    @staticmethod
    def _details(row):
        if row and row.get('site_id') == 'xianbao':
            return core.xianbao.describe(row)
        labels = {'confirmed': '奖励已确认', 'unconfirmed': '已登录，奖励未确认', 'account_not_verified': '站点未确认登录，Cookie 可能已失效',
                  'profile_not_verified': '个人资料页未返回可核对的登录 UID，请检查 Cookie 是否有效',
                  'uid_mismatch': '站点返回的 UID 与绑定账号不符',
                  'snapshot_missing': '未收到本地 CookieCloud 快照',
                  'chiphell_no_cookies': '快照里没有未过期的 Chiphell Cookie',
                  'chiphell_auth_missing': '快照里有 Chiphell Cookie，但缺少登录凭据',
                  'chiphell_cloud_missing_auth': '即时同步结果中没有 Chiphell 登录凭据',
                  'cloud_download_empty': 'MoviePilot 未返回可用的 CookieCloud 数据',
                  'cloud_not_configured': 'MoviePilot CookieCloud 配置不完整，请核对 Key、加密密码和远程地址（如使用远程）',
                  'cloud_same_cookies': '即时同步未取得不同的本站登录凭据',
                  'reward_page_unverified': '已登录，但积分/流水页面未显示可核对的账号',
                  'ReadTimeout': '读取超时', 'ConnectTimeout': '连接超时', 'ConnectionError': '连接失败',
                  'UnicodeDecodeError': 'CookieCloud 解密失败，请核对本机 KEY 与加密密码',
                  'JSONDecodeError': 'CookieCloud 数据解密或解析失败', 'ValueError': '未找到完整有效的本站登录 Cookie，或数据未通过校验'}
        def describe(status):
            code = str(status or '')
            if code.startswith('HTTP_') and code[5:].isdigit():
                return '站点返回 HTTP ' + code[5:]
            return labels.get(code, {'failed': '未通过', 'confirmed': '任务已确认'}.get(code, '站点请求未完成'))
        parts = [x.get('source', '') + '：' + describe(x.get('status')) for x in row.get('attempts', [])]
        if row.get('dian_error') and not row.get('attempts'):
            parts.append(describe(row['dian_error']))
        if row.get('error_type'):
            parts.append('检查未完成：' + labels.get(row['error_type'], '检查异常'))
        parts.extend(x.get('source', '') + '：' + labels.get(x.get('reason'), '来源暂不可用') for x in row.get('source_errors', []))
        refresh = row.get('cookiecloud_refresh') or {}
        if refresh.get('reason'):
            parts.append('CookieCloud：' + labels.get(refresh['reason'], '即时同步未完成'))
        if refresh.get('error_type'):
            parts.append('CookieCloud：' + labels.get(refresh['error_type'], '即时同步未完成'))
        return '；'.join(parts) or '无额外错误'
