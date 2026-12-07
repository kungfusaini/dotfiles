"""Generate/verify a Surge track on a private copy through Ardour's GUI engine.

Run via private-x11-run with: source session directory, Ardour package,
Surge package, JACK package. No control protocol is enabled in the real session.
"""
import array
import ctypes as C
import importlib.util
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

assert os.environ.get('HOME') == '/tmp/work/home', 'Use private-x11-run'
source, ardour, surge, jack = map(Path, sys.argv[1:5])
work = Path('/tmp/work')
root = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('setup', root / 'home/scripts/laptop-instrument-setup.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)
copy = work / source.name
shutil.copytree(source, copy, symlinks=True)
snapshot = copy / (source.name + '.ardour')
tree = ET.parse(snapshot)
protocol = tree.find(".//ControlProtocols/Protocol[@name='MCP HTTP Server (Experimental)']")
protocol.set('active', '1')
protocol.set('config', '')
tree.write(snapshot, encoding='UTF-8', xml_declaration=True)
config = Path(os.environ['XDG_CONFIG_HOME']) / 'ardour9'
config.mkdir(parents=True)
(config / '.a9').touch()
(config / 'ui_config').write_text('<Ardour><UI><Option name="check-announcements" value="0"/></UI></Ardour>')
(config / 'instant.xml').write_text('<instant><no-memory-warning/></instant>')
(config / 'config').write_text('<Ardour><Config/><ControlProtocols><Protocol name="MCP HTTP Server (Experimental)" active="1" config=""/></ControlProtocols></Ardour>')
setup.configure_ardour(config.parent)
sequence = 0


def rpc(method, params):
    global sequence
    sequence += 1
    request = urllib.request.Request('http://127.0.0.1:4820/mcp', data=json.dumps({
        'jsonrpc': '2.0', 'id': sequence, 'method': method, 'params': params,
    }).encode(), headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


server = gui = None
try:
    with (work / 'jack.log').open('w') as jacklog, (work / 'ardour.log').open('w') as guilog:
        server = subprocess.Popen([str(jack / 'bin/jackd'), '--no-realtime', '-d', 'dummy',
                                   '-r', '48000', '-p', '256'], stdout=jacklog, stderr=subprocess.STDOUT)
        time.sleep(1)
        assert server.poll() is None
        env = os.environ.copy()
        env['LV2_PATH'] = str(surge / 'lib/lv2') + ':' + str(ardour / 'lib/ardour9/LV2')
        vst_dir = Path.home() / '.vst3'
        vst_dir.mkdir(parents=True)
        (vst_dir / 'Surge XT.vst3').symlink_to(surge / 'lib/vst3/Surge XT.vst3', target_is_directory=True)
        scan_env = env.copy()
        scan_env['LD_LIBRARY_PATH'] = str(ardour / 'lib/ardour9')
        subprocess.run([str(ardour / 'lib/ardour9/ardour-vst3-scanner'), '-f',
                        str(vst_dir / 'Surge XT.vst3')], env=scan_env, stdout=guilog,
                       stderr=subprocess.STDOUT, check=True, timeout=30)
        gui = subprocess.Popen([str(ardour / 'bin/ardour9'), '-a', '-n', '-P', '-c',
                                'surge-fixture', str(copy)], env=env, stdout=guilog, stderr=subprocess.STDOUT)
        tools = None
        for _ in range(150):
            assert gui.poll() is None, (work / 'ardour.log').read_text()
            try:
                tools = rpc('tools/list', {})
                break
            except (urllib.error.URLError, TimeoutError):
                time.sleep(.2)
        assert tools is not None, 'Private MCP endpoint did not become ready'
        (work / 'tools.json').write_text(json.dumps(tools, indent=2))
        def call(name, arguments):
            response = rpc('tools/call', {'name': name, 'arguments': arguments})
            assert 'error' not in response, response
            result = response['result']
            assert not result.get('isError'), result
            if 'structuredContent' in result:
                return result['structuredContent']
            return json.loads(result['content'][0]['text'])

        available = call('plugin_list_available', {'search': 'Surge XT', 'type': 'vst3'})
        print('Surge discovery:', json.dumps(available), flush=True)
        added = call('tracks_add', {'type': 'midi', 'name': 'Surge XT', 'count': 1,
                                    'inputChannels': 1, 'outputChannels': 2, 'insert': 'end'})
        print('New track:', json.dumps(added), flush=True)
        listed = call('tracks_list', {})
        (work / 'tracks.json').write_text(json.dumps(listed, indent=2))
        tracks = [t for t in listed['tracks'] if t['name'] == 'Surge XT']
        assert len(tracks) == 1, listed
        track_id = tracks[0]['id']
        installed = call('plugin_add_by_unique_id', {'id': track_id, 'type': 'vst3',
            'uniqueId': 'ABCDEF019182FAEB566D624153675854', 'position': 0})
        print('Native plugin:', json.dumps(installed), flush=True)
        call('session_save', {})
        saved = ET.parse(snapshot)
        new_route = saved.find(f"./Routes/Route[@id='{track_id}']")
        assert new_route is not None
        # Main stereo pair only: scene A/B auxiliary outputs must not be summed
        # into Master as duplicate copies of the same synth signal.
        outputs = new_route.find("IO[@direction='Output']")
        for port in outputs.findall('Port'):
            if port.get('type') == 'audio' and not port.get('name').endswith(('audio_out 1', 'audio_out 2')):
                for connection in list(port):
                    port.remove(connection)
        ET.ElementTree(new_route).write(work / 'surge-route.xml', encoding='UTF-8')
        playlist = saved.find(f"./Playlists/Playlist[@id='{new_route.get('midi-playlist')}']")
        assert playlist is not None and not playlist.findall('Region')
        ET.ElementTree(playlist).write(work / 'surge-playlist.xml', encoding='UTF-8')
        (work / 'fixture.json').write_text(json.dumps({'route_id': track_id,
            'id_counter': saved.getroot().get('id-counter'), 'session': source.name}, indent=2))
        # Reopen the exact add-only transplant, not Ardour's reserialized copy
        # of the old song. Only the test-only protocol differs from live state.
        import re
        baseline = (source / (source.name + '.ardour')).read_text()
        route_xml = ET.tostring(new_route, encoding='unicode')
        playlist_xml = ET.tostring(playlist, encoding='unicode')
        candidate = baseline.replace('</Routes>', route_xml + '</Routes>', 1)
        candidate = candidate.replace('</Playlists>', playlist_xml + '</Playlists>', 1)
        candidate = re.sub(r'(<Session\b[^>]*\bid-counter=")[0-9]+',
                           lambda m: m.group(1) + saved.getroot().get('id-counter'), candidate, count=1)
        before_tree = ET.fromstring(baseline)
        after_tree = ET.fromstring(candidate)
        assert after_tree.get('id-counter') == saved.getroot().get('id-counter')
        reversed_text = candidate.replace(route_xml, '', 1).replace(playlist_xml, '', 1)
        reversed_text = re.sub(r'(<Session\b[^>]*\bid-counter=")[0-9]+',
                              lambda m: m.group(1) + before_tree.get('id-counter'), reversed_text, count=1)
        assert reversed_text == baseline, 'Candidate changed existing session bytes'
        definitions = {'Route', 'Controllable', 'AutomationList', 'IO', 'Processor', 'Playlist'}
        existing_ids = {n.get('id') for n in before_tree.iter() if n.tag in definitions and n.get('id')}
        added_ids = {n.get('id') for node in (new_route, playlist) for n in node.iter()
                     if n.tag in definitions and n.get('id')}
        assert not existing_ids & added_ids, 'New track IDs collide with existing state'
        assert int(after_tree.get('id-counter')) >= max(map(int, added_ids))
        (work / 'candidate.ardour').write_text(candidate)
        gui.terminate()
        gui.wait(timeout=10)
        candidate_tree = ET.ElementTree(ET.fromstring(candidate))
        test_protocol = candidate_tree.find(".//ControlProtocols/Protocol[@name='MCP HTTP Server (Experimental)']")
        test_protocol.set('active', '1')
        test_protocol.set('config', '')
        candidate_tree.write(snapshot, encoding='UTF-8', xml_declaration=True)
        gui = subprocess.Popen([str(ardour / 'bin/ardour9'), '-a', '-n', '-P', '-c',
                                'surge-fixture', str(copy)], env=env, stdout=guilog, stderr=subprocess.STDOUT)
        for _ in range(150):
            try:
                info = call('track_get_info', {'id': track_id})
                break
            except (urllib.error.URLError, TimeoutError):
                time.sleep(.2)
        assert any(p['name'] == 'Surge XT' and p['enabled'] for p in info['plugins']), info
        region = call('midi_region_add_bbt', {'trackId': track_id, 'name': 'Private test only',
                      'startBar': 1, 'startBeat': 1, 'endBar': 2, 'endBeat': 1})
        call('midi_note_add_region_beat', {'regionId': region['created']['regionId'],
             'note': 60, 'velocity': 90, 'channel': 1, 'lengthBeats': 2, 'regionBeat': .25})
        # Record the new track's own output, not Master/the existing piano.
        # JACK is the private dummy server and cannot address desktop devices.
        library = C.CDLL(str(jack / 'lib/libjack.so.0'))
        def declare(name, result, arguments):
            fn = getattr(library, name)
            fn.restype, fn.argtypes = result, arguments
            return fn
        ptr, uint, text = C.c_void_p, C.c_uint, C.c_char_p
        open_client = declare('jack_client_open', ptr, [text, C.c_int, ptr])
        close_client = declare('jack_client_close', C.c_int, [ptr])
        register = declare('jack_port_register', ptr, [ptr, text, text, C.c_ulong, C.c_ulong])
        get_buffer = declare('jack_port_get_buffer', ptr, [ptr, uint])
        port_name = declare('jack_port_name', text, [ptr])
        activate = declare('jack_activate', C.c_int, [ptr])
        deactivate = declare('jack_deactivate', C.c_int, [ptr])
        connect = declare('jack_connect', C.c_int, [ptr, text, text])
        callback_type = C.CFUNCTYPE(C.c_int, uint, ptr)
        set_callback = declare('jack_set_process_callback', C.c_int, [ptr, callback_type, ptr])
        chunks = []
        client = open_client(b'surge-proof-recorder', 1, None)
        assert client
        try:
            port = register(client, b'audio', b'32 bit float mono audio', 1, 0)
            @callback_type
            def process(frames, unused):
                chunks.append(C.string_at(get_buffer(port, frames), frames * 4))
                return 0
            assert set_callback(client, process, None) == 0
            assert activate(client) == 0
            assert connect(client, b'surge-fixture:Surge XT/audio_out 1', port_name(port)) == 0
            # The control surface can bind before GUI startup has restored the
            # saved playhead. Wait for that restore before requesting transport.
            time.sleep(1)
            call('transport_goto_start', {})
            for _ in range(100):
                position = call('transport_get_state', {})
                if position['sample'] == 0 and position['state'] == 'stopped':
                    break
                time.sleep(.05)
            assert position['sample'] == 0, position
            chunks.clear()
            call('transport_play', {})
            for _ in range(100):
                transport = call('transport_get_state', {})
                if transport['rolling']:
                    break
                time.sleep(.05)
            assert transport['rolling'], transport
            time.sleep(2)
            print('Private transport:', json.dumps(call('transport_get_state', {})), flush=True)
            call('transport_stop', {})
        finally:
            deactivate(client)
            close_client(client)
        audio = b''.join(chunks)
        (work / 'surge-test.f32').write_bytes(audio)
        samples = array.array('f')
        samples.frombytes(audio)
        peak = max(map(abs, samples), default=0)
        rms = math.sqrt(sum(v*v for v in samples)/max(1, len(samples)))
        print('Private audio:', len(samples), peak, rms, flush=True)
        assert peak > .005 and rms > .001, f'Silent Surge: peak={peak}, rms={rms}'
        result = {'native_gui_reopen': 'passed', 'midi_audio': 'passed',
                  'samples': len(samples), 'peak': peak, 'rms': rms,
                  'fixture': 'blank; test note/source only exist in the private copy'}
        (work / 'results.json').write_text(json.dumps(result, indent=2))
        (work / 'reopen-info.json').write_text(json.dumps(info, indent=2))
        print(json.dumps(result, indent=2), flush=True)
finally:
    for process in (gui, server):
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
