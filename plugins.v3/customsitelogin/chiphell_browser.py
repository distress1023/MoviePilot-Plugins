"""Run the isolated Chiphell browser worker without exposing cookies in logs."""
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def run_worker(candidate, proxy=None, should_stop=None, timeout=120):
    args = [sys.executable, str(Path(__file__).with_name('chiphell_worker.py'))]
    debug = Path('/config/custom-site-login/chiphell-worker-last.log')
    debug.parent.mkdir(mode=0o700, exist_ok=True)
    debug_handle = open(debug, 'w')
    os.chmod(debug, 0o600)
    process = subprocess.Popen(
        args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=debug_handle,
        text=True, start_new_session=True)
    pending = json.dumps({
        'candidate': {'label': candidate.get('label', ''), 'cookies': candidate.get('cookies') or []},
        'proxy': proxy,
        'timeout': timeout,
    })
    end = time.monotonic() + timeout
    try:
        while True:
            if should_stop and should_stop():
                raise InterruptedError('cancelled')
            if time.monotonic() > end:
                raise TimeoutError('worker deadline')
            try:
                output, _ = process.communicate(input=pending, timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                pending = None
        if process.returncode or len(output) > 1024 * 1024:
            raise RuntimeError('worker failed')
        result = json.loads(output)
        if not isinstance(result, dict):
            raise RuntimeError('worker returned invalid data')
        return result
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=5)
        debug_handle.close()
        for stream in (process.stdin, process.stdout):
            if stream is not None:
                stream.close()
