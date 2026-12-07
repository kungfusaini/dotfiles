"""Live bounded isolation proof. Run only through kontakt-setup --probe."""
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.request


def main():
    tmp = os.stat('/tmp')
    assert f'{tmp.st_dev}:{tmp.st_ino}' != os.environ['NI_WINE_HOST_TMP']
    assert os.readlink('/proc/self/ns/net') != os.environ['NI_WINE_HOST_NETNS']
    assert not any(k in os.environ for k in ('DISPLAY', 'WAYLAND_DISPLAY', 'DBUS_SESSION_BUS_ADDRESS', 'PULSE_SERVER'))
    assert not Path('/run/user/1000').exists()
    assert urllib.request.urlopen('https://example.com', timeout=20).status == 200
    server = subprocess.Popen([
        os.environ['KONTAKT_XVFB'], ':90', '-screen', '0', '1280x1024x24', '-nolisten', 'tcp',
    ])
    try:
        for _ in range(100):
            if server.poll() is not None:
                raise RuntimeError('Private Xvfb exited before readiness')
            if Path('/tmp/.X11-unix/X90').exists():
                break
            time.sleep(.05)
        with socket.socket(socket.AF_UNIX) as client:
            client.connect('/tmp/.X11-unix/X90')
        print('PASS: private mount/network/PID environment, HTTPS, and isolated Xvfb socket', flush=True)
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


if __name__ == '__main__':
    main()
