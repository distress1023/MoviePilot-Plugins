"""Isolated headless-browser visit for Chiphell daily login and reward pages."""
import json
import sys
import time

ORIGIN = 'https://www.chiphell.com/'
TRIGGER_PATH = 'home.php?mod=spacecp&ac=pm&op=checknewpm'
PAGES = (
    'forum.php',
    'home.php?mod=spacecp&ac=credit&op=base',
    'home.php?mod=spacecp&ac=credit&op=log&suboperation=creditrulelog',
    'home.php?mod=spacecp&ac=credit&op=log',
)
MAX_HTML = 2 * 1024 * 1024


def _block_reason(status, content):
    if status and status != 200:
        return 'HTTP_' + str(status)
    if len(content) > MAX_HTML:
        return 'ResponseTooLarge'
    if '请求已被站点的安全策略拦截' in content or 'Restricted Access' in content and 'EdgeOne' in content:
        return 'edgeone_blocked'
    if 'EO_Bot_Ssid' in content:
        return 'edgeone_challenge'
    return ''


def execute(payload):
    candidate = payload.get('candidate') or {}
    proxy = payload.get('proxy')
    timeout_ms = max(15000, min(30000, int(payload.get('timeout', 120)) * 1000 // 4))
    from cloakbrowser import launch
    browser = None
    context = None
    try:
        options = {
            'headless': True,
            'args': ['--no-sandbox', '--disable-dev-shm-usage'],
            'locale': 'zh-CN',
            'timezone': 'Asia/Shanghai',
        }
        if proxy:
            options['proxy'] = proxy
        browser = launch(**options)
        context = browser.new_context(viewport={'width': 1100, 'height': 900}, device_scale_factor=1)
        cookies = []
        for c in candidate.get('cookies') or []:
            if not isinstance(c, dict):
                continue
            raw_domain = str(c.get('domain') or '').strip()
            if raw_domain.lstrip('.').lower() not in ('chiphell.com', 'www.chiphell.com'):
                continue
            name, value = c.get('name'), c.get('value')
            if not isinstance(name, str) or not isinstance(value, str) or not name or not value:
                continue
            cookie = {
                'name': name, 'value': value, 'domain': raw_domain,
                'path': c.get('path') or '/', 'secure': bool(c.get('secure')),
                'httpOnly': bool(c.get('httpOnly')),
            }
            cookies.append(cookie)
        if cookies:
            context.add_cookies(cookies)
        page = context.new_page()

        error = ''
        for attempt in range(2):
            try:
                response = page.goto(ORIGIN + 'forum.php', wait_until='domcontentloaded', timeout=timeout_ms)
                status = response.status if response else 0
                page.wait_for_timeout(1200)
                content = page.content()
                error = _block_reason(status, content)
                if not error and 'chiphell' not in page.title().lower():
                    error = 'unexpected_page'
                if not error:
                    break
            except Exception as exc:
                error = type(exc).__name__
            if attempt == 0:
                page.wait_for_timeout(1500)
        if error:
            return {'ok': False, 'status': error, 'stage': 'open'}

        trigger = {'ok': False, 'status': 'not_attempted'}
        try:
            response = page.goto(f'{ORIGIN}{TRIGGER_PATH}&rand={int(time.time())}',
                                 wait_until='domcontentloaded', timeout=timeout_ms)
            status = response.status if response else 0
            content = page.content()
            reason = _block_reason(status, content)
            if not reason:
                trigger = {'ok': True, 'status': 'ok'}
            else:
                trigger = {'ok': False, 'status': reason}
        except Exception as exc:
            trigger = {'ok': False, 'status': type(exc).__name__}
        page.wait_for_timeout(400)

        pages = []
        for path in PAGES:
            try:
                response = page.goto(ORIGIN + path, wait_until='domcontentloaded', timeout=timeout_ms)
                status = response.status if response else 0
                page.wait_for_timeout(250)
                content = page.content()
                reason = _block_reason(status, content)
                if reason:
                    return {'ok': False, 'status': reason, 'stage': 'read', 'page': path,
                            'trigger': trigger, 'pages': pages}
                pages.append(content)
            except Exception as exc:
                return {'ok': False, 'status': type(exc).__name__, 'stage': 'read', 'page': path,
                        'trigger': trigger, 'pages': pages}
        return {'ok': True, 'trigger': trigger, 'pages': pages}
    except Exception as exc:
        return {'ok': False, 'status': type(exc).__name__, 'stage': 'launch'}
    finally:
        if context:
            try:
                context.close()
            except Exception:
                pass
        if browser:
            try:
                browser.close()
            except Exception:
                pass


if __name__ == '__main__':
    try:
        payload = json.loads(sys.stdin.read(1024 * 1024))
        result = execute(payload)
    except Exception as exc:
        result = {'ok': False, 'status': type(exc).__name__, 'stage': 'launch'}
    print(json.dumps(result, ensure_ascii=False))
