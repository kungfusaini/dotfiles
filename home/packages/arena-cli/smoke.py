"""Installed binary checks against a private fake API; no desktop or live auth."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

requests = []
class API(BaseHTTPRequestHandler):
    def do_GET(self):
        requests.append((self.command, self.path, self.headers.get('Authorization')))
        body = json.dumps({'error': 'Unauthorized'}).encode()
        self.send_response(401)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *_):
        pass

with tempfile.TemporaryDirectory() as root:
    env = {k: v for k, v in os.environ.items() if not k.startswith('ARENA_')}
    env.update(HOME=root, XDG_CONFIG_HOME=f'{root}/config', NO_COLOR='1')
    def run(*args):
        return subprocess.run([sys.argv[1], *args], env=env, cwd=root,
                              capture_output=True, text=True, timeout=30)
    assert run('--version').returncode == 0
    assert 'search' in run('--help').stdout
    assert 'scope' in run('search', '--help').stdout
    bad = run('--json', 'no-such-command')
    assert bad.returncode == 1, bad
    assert json.loads(bad.stderr)['type'] == 'unknown_command'
    api = ThreadingHTTPServer(('127.0.0.1', 0), API)
    worker = threading.Thread(target=api.serve_forever, daemon=True)
    worker.start()
    try:
        env['ARENA_API_URL'] = f'http://127.0.0.1:{api.server_port}'
        Path(root, '.env').write_text('ARENA_TOKEN=must-not-load\nARENA_API_URL=https://invalid.example\n')
        result = run('--json', 'whoami')
        assert result.returncode == 2, result
        assert json.loads(result.stderr)['type']
        assert requests and requests[-1][0:2] == ('GET', '/v3/me'), requests
        assert requests[-1][2] is None, requests
        cfg = Path(root, 'config/arena')
        cfg.mkdir(parents=True, mode=0o700)
        (cfg / 'config.json').write_text(json.dumps({'token': 'dummy-installed-token'}))
        result = run('--json', 'whoami')
        assert result.returncode == 2
        assert requests[-1][2] == 'Bearer dummy-installed-token', requests
        assert all(method == 'GET' for method, *_ in requests)
    finally:
        api.shutdown()
        api.server_close()
        worker.join()
print('Installed CLI: help, JSON errors, XDG auth, cwd-env isolation and GET-only fake API pass')
