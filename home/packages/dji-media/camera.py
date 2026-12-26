"""Bounded Nano media sessions using the pinned MIT osmo-client, no web server/decoder."""
from __future__ import annotations

import asyncio
import hashlib
import os
import subprocess
import threading
import time
import urllib.parse
import urllib.request

from media import DEFAULT_MAX, check_cancel


class CameraError(ValueError):
    """Deliberately public message; upstream exceptions must not cross this boundary."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        raise ValueError('camera HTTP redirects are not allowed')


def public_file(item):
    return {key: item.get(key) for key in ('source_id', 'name', 'size', 'type', 'duration', 'stamp', 'fps')}


async def camera_operation(cat, req):
    # Upstream diagnostics may include packet contents. Never enable those from this integration.
    os.environ.pop('OSMO_VIDEO_DUMP', None)
    # The protocol writes operational messages to stdout. These include device/network identifiers;
    # suppress them, do not capture them into the agent transcript or a persistent log.
    import contextlib
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        try:
            return await _operation(cat, req)
        except CameraError:
            raise
        except Exception:
            raise CameraError('camera operation failed; originals retained; private protocol details suppressed') from None


async def _operation(cat, req):
    from camlink import ble, camera as commands, datalink, media, wifi
    from camlink.models import NANO
    from camlink.protocol import CAMERA_HOST
    from camlink.registry import CameraRegistry, DEFAULT_TRANSPORT
    from client.app import App

    known = CameraRegistry().last_used()
    if not known or known.get('model_id') != NANO:
        raise CameraError('no previously paired Nano; first pairing must be arranged separately')
    if known.get('network') or known.get('in_station'):
        raise CameraError('shared-network camera mode is not supported by this first slice')
    if datalink.DUMP_DIR:
        raise CameraError('upstream diagnostics must be disabled')
    home = wifi.current_network()
    already = wifi.on_camera_network(known.get('ssid', ''))
    if not already and not req.get('allow_wifi_switch', False):
        raise CameraError('camera needs its Wi-Fi; obtain approval then set allow_wifi_switch=true, or use an approved local file')
    if not already and not home:
        raise CameraError('cannot safely switch Wi-Fi without a known connection to restore')
    # Reuse upstream listing, but restrict all command requests to media-mode and list queries.
    class MediaApp(App):
        entered_media = False

        def request(self, cmd_set, cmd_id, payload=b'', **kwargs):
            check_cancel()
            if (cmd_set, cmd_id) not in {(0x02, 0x0C), (0x00, 0x26)}:
                raise ValueError('non-media command blocked')
            answer = super().request(cmd_set, cmd_id, payload, **kwargs)
            if (cmd_set, cmd_id) == (0x02, 0x0C) and payload == commands.ENTER_MEDIA and answer.get('ok'):
                self.entered_media = True
            return answer

    app = MediaApp()
    app.allow_delete = False
    app.target = known['address']
    app.use_camera(known['address'], known.get('name') or 'Nano')
    app.media_hold = True
    link = ble.BleLink()
    session = None
    thread = None
    switched = False
    cleanup_problem = False
    camera_key = hashlib.sha256(known['address'].encode()).hexdigest()
    phase = 'Bluetooth connection'
    try:
        check_cancel()
        await asyncio.wait_for(link.connect(known['address'], approve_timeout=20), timeout=40)
        check_cancel()
        if not already:
            phase = 'Wi-Fi connection'
            switched = True  # join may partially change connectivity before failing
            # Reuse the already-provisioned NetworkManager profile. Do not put passwords in argv
            # or invent/update profiles as an incidental consequence of listing footage.
            joined = await asyncio.to_thread(subprocess.run,
                ['nmcli', '--wait', '30', 'connection', 'up', 'id', link.ssid],
                capture_output=True, timeout=40)
            if joined.returncode or not wifi.on_camera_network(link.ssid):
                raise CameraError('saved camera Wi-Fi profile did not connect; provisioning requires a separate setup')
        check_cancel()
        phase = 'media handshake'
        transport = known.get('transport') or DEFAULT_TRANSPORT
        if transport.get('poke', True):
            await asyncio.to_thread(datalink.poke, CAMERA_HOST)
        session = datalink.Datalink(host=CAMERA_HOST, port=transport.get('port', datalink.DATALINK_PORT),
                                    on_message=app.on_message, start_live_view=False, topics=())
        app.datalink = session
        failures = []
        def run_session():
            try:
                session.run()
            except Exception:
                failures.append(True)
        thread = threading.Thread(target=run_session, daemon=True)
        thread.start()
        deadline = time.monotonic() + 13
        while not session.ready.is_set():
            check_cancel()
            if failures or time.monotonic() > deadline:
                raise CameraError('camera did not complete the media handshake')
            await asyncio.sleep(0.1)
        app.state.connected = True
        phase = 'fresh media listing'
        result = await asyncio.to_thread(app.list_media)
        check_cancel()
        if not result.get('ok'):
            raise CameraError('camera media listing failed; originals retained')
        snapshot = app.media_snapshot()
        stores = snapshot.get('stores', {})
        if not any(value == 'ok' for value in stores.values()):
            raise CameraError('camera storage did not answer; not treating this as an empty library')
        files = snapshot['files']
        # sqlite connection stays on its owning thread.
        items = cat.remember_sources(camera_key, files)
        if req['action'] == 'camera_list':
            offset, limit = req.get('offset', 0), req.get('limit', 25)
            return {'items': [public_file(f) for f in items[offset:offset + limit]],
                    'total': len(items), 'offset': offset, 'limit': limit,
                    'partial': snapshot.get('partial', False), 'stores': stores,
                    'coverage': 'reported by upstream; not independently proven complete',
                    'camera_session': 'released after operation; no live preview requested'}
        selected = next((f for f in items if f['source_id'] == req['source_id']), None)
        if selected is None:
            raise CameraError('source no longer matches a fresh camera listing; list and choose again')
        phase = 'media download'
        max_bytes = req.get('max_bytes', DEFAULT_MAX)
        # Validate budget before opening HTTP and before allocating local scratch.
        size = selected.get('size')
        if type(size) is not int or not 0 < size <= max_bytes:
            raise CameraError('selected clip exceeds max_bytes or has no valid size')
        path = urllib.parse.quote(selected['path'], safe='/')
        url = media.http_url(int(selected['storage']), path, CAMERA_HOST)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        # Catalogue owns sqlite on this event-loop thread. Network/disk work runs on a worker with
        # its own connection, while BLE keepalive and datalink acknowledgements stay responsive.
        def transfer():
            from media import Catalogue
            worker = Catalogue(cat.state, cat.library)
            try:
                with opener.open(url, timeout=15) as response:
                    if response.status != 200:
                        raise ValueError('camera did not return a full original')
                    length = response.headers.get('Content-Length')
                    if length is not None and (not length.isdigit() or int(length) != size):
                        raise ValueError('HTTP size differs from the fresh camera listing')
                    return worker.import_stream(selected['name'], size, response, max_bytes)
            finally:
                worker.close()
        imported = await asyncio.to_thread(transfer)
        with cat.db:
            cat.db.execute('UPDATE sources SET asset=? WHERE id=?', (imported['asset']['id'], selected['source_id']))
        return imported
    except CameraError:
        raise
    except Exception:
        raise CameraError(f'camera {phase} failed; originals retained; no private protocol details logged') from None
    finally:
        if session is not None:
            # Even after cancellation, leave only the media mode we entered, no capture/settings writes.
            if app.entered_media:
                try:
                    if session.ready.is_set() and not session.stopped.is_set():
                        released = await asyncio.to_thread(App.request, app, 0x02, 0x0C, commands.LEAVE_MEDIA, timeout=2)
                        cleanup_problem = not released.get('ok', False)
                    else:
                        cleanup_problem = True
                except Exception:
                    cleanup_problem = True
            session.stop()
            if thread is not None:
                await asyncio.to_thread(thread.join, 13)
        try:
            await asyncio.wait_for(link.close(), timeout=10)
        except Exception:
            cleanup_problem = True
        if switched:
            try:
                await asyncio.to_thread(wifi.restore, home)
                if wifi.current_network() != home:
                    cleanup_problem = True
            except Exception:
                cleanup_problem = True
        if cleanup_problem:
            raise CameraError('camera operation ended but media-mode/connection cleanup needs attention; verify the camera, Bluetooth and original Wi-Fi before retrying')
