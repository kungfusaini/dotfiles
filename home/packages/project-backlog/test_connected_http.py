"""Opt-in built native HTTP/UI integration; all records, servers and browsers are disposable."""
import json
import os
from pathlib import Path
import socket
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).parent.resolve()

@unittest.skipUnless(os.environ.get('BACKLOG_TEST_BINARY'), 'set BACKLOG_TEST_BINARY to the patched native Backlog')
class NativeConnectedTests(unittest.TestCase):
    def test_native_http_and_optional_headless_ui(self):
        cache = Path.home() / '.cache/command-center-evaluations'
        cache.mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix='connected-ui.', dir=cache))
        print(f'Connected HTTP/UI artifacts: {root}', flush=True)
        project, alpha, beta, foreign, disabled = [str(uuid.uuid4()) for _ in range(5)]
        native_pm = os.environ.get('BACKLOG_NEW_PROJECT_PM') == '1'
        data = root / 'data'; home = data / 'projects' / project
        home.mkdir(parents=True)
        (data / 'projects.json').write_text(json.dumps({'version': 1, 'projects': [{'id': key, 'name': name, 'mainDirectory': str(root), **({'workingRecords':'backlog'} if native_pm and key != disabled else {})} for key, name in [(project, 'Fixture project'), (foreign, 'Second project'), (disabled, 'Not enabled')]]}))
        for key in [foreign, disabled]:
            foreign_home = data / 'projects' / key
            foreign_home.mkdir(parents=True)
            (foreign_home / 'streams.json').write_text(json.dumps({'version': 1, 'streams': []}))
        streams = [{'id': alpha, 'name': 'Alpha'}, {'id': beta, 'name': 'Beta'}]
        (home / 'streams.json').write_text(json.dumps({'version': 1, 'streams': streams}))
        ports = []
        for _ in range(4):
            with socket.socket() as s:
                s.bind(('127.0.0.1', 0)); ports.append(s.getsockname()[1])
        scopes = [{'projectId': project, 'streamId': key if key != project else None, 'port': port} for key, port in zip([project, alpha, beta, foreign], ports)]
        scopes[-1]['projectId'] = foreign; scopes[-1]['streamId'] = None
        config = root / 'settings.json'; config.write_text(json.dumps({'binary': os.environ['BACKLOG_TEST_BINARY'], 'scopes': [] if native_pm else scopes, 'projects': [], 'newProjects':native_pm, 'defaultPorts':[min(ports),max(ports)]}))
        if native_pm:
            # Explicit test-server use: previously reserved aliases in the shared pool.
            # Creation itself has a separate no-allocation acceptance test.
            (data/'.backlog-default-ports.json').write_text(json.dumps({'version':1,'ports':dict(zip([project,alpha,beta,foreign],ports))}))
        env = {**os.environ, 'PROJECT_OBJECT_DATA_DIR': str(data), 'PROJECT_BACKLOG_CONFIG': str(config), 'PYTHONPATH': str(ROOT.parent / 'project-object/lib'), 'PYTHONDONTWRITEBYTECODE': '1'}
        stores = {}
        for key, name in [(project, 'Fixture project'), (alpha, 'Alpha'), (beta, 'Beta'), (foreign, 'Second project')]:
            scope_home = data / 'projects' / foreign if key == foreign else home if key == project else home / 'streams' / key
            store = scope_home / 'issues'; store.mkdir(parents=True); stores[key] = store
            child_env = {**env, 'BACKLOG_CWD': str(store)}
            subprocess.run([os.environ['BACKLOG_TEST_BINARY'], 'init', name + ' — Issues', '--defaults', '--no-git', '--integration-mode', 'none', '--auto-open-browser', 'false'], cwd=store, env=child_env, check=True, capture_output=True, timeout=30)
            subprocess.run([os.environ['BACKLOG_TEST_BINARY'], 'task', 'create', name + ' work', '--plain'], cwd=store, env=child_env, check=True, capture_output=True, timeout=15)
            subprocess.run([os.environ['BACKLOG_TEST_BINARY'], 'doc', 'create', name + ' documentation', '--plain'], cwd=store, env=child_env, check=True, capture_output=True, timeout=15)
        subprocess.run([os.environ['BACKLOG_TEST_BINARY'], 'doc', 'update', 'doc-1', '--content', f'# Project goal\nSupports http://127.0.0.1:{ports[1]}/tasks/TASK-1/alpha-work'], cwd=stores[project], env={**env, 'BACKLOG_CWD': str(stores[project])}, check=True, capture_output=True)
        subprocess.run([os.environ['BACKLOG_TEST_BINARY'], 'doc', 'update', 'doc-1', '--content', '# Readable heading\n<!-- SECTION:DESCRIPTION:BEGIN -->\n**Formatted detail**\n\n**Attribute probe**<!--rehype:style=background-image:url(https://tracker.invalid/style)-->\n<!-- SECTION:DESCRIPTION:END -->\n<img src="https://tracker.invalid/html">\n![Hidden image](https://tracker.invalid/pixel)\n[Same owner](/documentation/doc-1)\n[Missing task](/tasks/TASK-99)\n[Evidence](./evidence.md)' ], cwd=stores[alpha], env={**env, 'BACKLOG_CWD':str(stores[alpha])}, check=True, capture_output=True)
        subprocess.run([os.environ['BACKLOG_TEST_BINARY'], 'doc', 'update', 'doc-1', '--content', '# Heading only\nPlain content.'], cwd=stores[beta], env={**env, 'BACKLOG_CWD':str(stores[beta])}, check=True, capture_output=True)
        beta_config = stores[beta] / 'backlog/config.yml'
        beta_config.write_text(beta_config.read_text().replace('labels: []', 'labels: [review-label]'))
        # Explicit owner-open may start a server, but no real user service/window is touched.
        fakebin = root / 'bin'; fakebin.mkdir()
        (fakebin / 'systemctl').write_text('#!/bin/sh\nexit 0\n'); (fakebin / 'systemctl').chmod(0o755)
        fixture_bridge = fakebin / 'project-backlog'
        shutil.copyfile(ROOT / 'project-backlog.py', fixture_bridge); fixture_bridge.chmod(0o755)
        shutil.copyfile(ROOT / 'connected_records.py', fakebin / 'connected_records.py')
        shutil.copyfile(ROOT / 'registry_migration.py', fakebin / 'registry_migration.py')
        env['PATH'] = str(fakebin) + ':' + os.environ['PATH']
        url = f'http://127.0.0.1:{ports[0]}'
        server_log = (root / 'server.log').open('w')
        server = subprocess.Popen([sys.executable, str(fixture_bridge), 'serve', '--scope', project], env=env, stdout=server_log, stderr=server_log)
        foreign_server = subprocess.Popen([sys.executable, str(fixture_bridge), 'serve', '--scope', foreign], env=env, stdout=server_log, stderr=server_log)
        alpha_server = subprocess.Popen([sys.executable, str(fixture_bridge), 'serve', '--scope', alpha], env=env, stdout=server_log, stderr=server_log)
        beta_server = subprocess.Popen([sys.executable, str(fixture_bridge), 'serve', '--scope', beta], env=env, stdout=server_log, stderr=server_log)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def request(path, body=None, headers=None):
            req = urllib.request.Request(url + path, data=json.dumps(body).encode() if body is not None else None, headers={'Content-Type': 'application/json', **(headers or {})})
            with opener.open(req, timeout=30) as response:
                self.assertEqual(response.headers.get('Cache-Control'), 'no-store')
                return json.load(response)
        browser_env = {**os.environ, 'PI_SESSION_ID': 'connected-ui-' + uuid.uuid4().hex}
        browser_open = False
        def browser(*args):
            r = subprocess.run(['pi-browser', *args], env=browser_env, capture_output=True, text=True, timeout=90)
            with (root / 'browser.log').open('a') as log: log.write('COMMAND ' + args[0] + '\n' + r.stdout + r.stderr + '\n')
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            return r.stdout
        try:
            deadline = time.monotonic() + 25
            while True:
                try:
                    first = request('/api/connected'); break
                except (OSError, ValueError) as error:
                    if server.poll() is not None or time.monotonic() > deadline:
                        detail = error.read().decode() if isinstance(error, urllib.error.HTTPError) else str(error)
                        self.fail((root / 'server.log').read_text() + '\nAPI: ' + detail)
                    time.sleep(0.1)
            self.assertEqual(len(first['scopes']), 3)
            self.assertTrue(all(not s.get('error') for s in first['scopes']))
            self.assertEqual(len([r for r in first['records'] if r['id'] == 'TASK-1']), 3)
            self.assertEqual(len(set(r['key'] for r in first['records'])), 6)
            self.assertTrue(request('/api/connected/capabilities')['enabled'])
            for headers in [{'Origin': 'https://foreign.invalid'}, {'Host': 'foreign.invalid'}]:
                with self.assertRaises(urllib.error.HTTPError) as error: request('/api/connected', headers=headers)
                self.assertEqual(error.exception.code, 403)
            global_view = request('/api/connected?view=everything')
            self.assertEqual(len(global_view['scopes']), 5)
            self.assertTrue(next(s for s in global_view['scopes'] if s['key'] == disabled)['error'])
            foreign_task = next(r for r in global_view['records'] if r['projectId'] == foreign and r['kind'] == 'task')
            self.assertNotIn(foreign_task['key'], [r['key'] for r in first['records']])
            with self.assertRaises(urllib.error.HTTPError): request('/api/connected/open', {'key': foreign_task['key']})
            self.assertEqual(request('/api/connected/open', {'key': foreign_task['key'], 'view': 'everything'})['url'], f'http://127.0.0.1:{ports[3]}/tasks/TASK-1')
            subprocess.run([os.environ['BACKLOG_TEST_BINARY'], 'task', 'edit', 'TASK-1', '-s', 'Done'], cwd=stores[foreign], env={**env, 'BACKLOG_CWD': str(stores[foreign])}, check=True, capture_output=True)
            if os.environ.get('BACKLOG_CONNECTED_UI') == '1':
                # Enough cards to reproduce selection below the viewport, not just at the top.
                for n in range(12):
                    subprocess.run([os.environ['BACKLOG_TEST_BINARY'], 'task', 'create', f'Long board item {n}', '--plain'], cwd=stores[project], env={**env, 'BACKLOG_CWD': str(stores[project])}, check=True, capture_output=True)
                browser('open', url + '/connected'); browser_open = True
                code = f'''async page => {{
                  const remoteRequests = [];
                  await page.route('https://tracker.invalid/**', route => {{remoteRequests.push(route.request().url()); return route.fulfill({{status:204}});}});
                  await page.getByRole('heading', {{name:'The big picture',exact:true}}).waitFor();
                  await page.getByRole('region', {{name:'Task overview',exact:true}}).waitFor();
                  if (await page.getByRole('textbox', {{name:'Search project',exact:true}}).count()) throw Error('local search leaked into dashboard');
                  await page.screenshot({{path:'{root}/dashboard-desktop.png'}});
                  await page.setViewportSize({{width:390,height:844}});
                  const preview = page.getByRole('region', {{name:'Project board',exact:true}}).getByRole('button', {{name:/TASK-/}}).first();
                  const previewBox = await preview.boundingBox();
                  if (!previewBox || previewBox.y >= 844) throw Error('mobile dashboard puts all tasks below first screen');
                  if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)) throw Error('mobile dashboard overflows horizontally');
                  await page.screenshot({{path:'{root}/dashboard-mobile.png'}});
                  await preview.click();
                  await page.getByRole('button', {{name:'Close record',exact:true}}).click();
                  await page.goto('{url}/connected?scope={beta}&tab=documents');
                  await page.getByRole('button', {{name:'Beta / doc-1: Beta documentation',exact:true}}).click();
                  const mobileDetail = page.getByRole('dialog', {{name:'Selected record',exact:true}});
                  await mobileDetail.getByRole('heading', {{name:'Heading only',exact:true}}).waitFor();
                  const mobileClose = mobileDetail.getByRole('button', {{name:'Close record',exact:true}});
                  const mobileEdit = mobileDetail.getByRole('button', {{name:'Open in owning editor',exact:true}});
                  await mobileEdit.focus(); await mobileEdit.press('Tab');
                  if (!await mobileClose.evaluate(el => el === document.activeElement)) throw Error('mobile forward focus escaped');
                  await mobileClose.press('Shift+Tab');
                  if (!await mobileEdit.evaluate(el => el === document.activeElement)) throw Error('mobile backward focus reached hidden anchor');
                  await mobileEdit.click();
                  const mobileFrame = page.frameLocator('iframe');
                  await mobileFrame.getByRole('button', {{name:'Edit',exact:true}}).waitFor();
                  const lastFrameControl = mobileFrame.locator('button:visible:enabled:not([tabindex="-1"]), a[href]:visible:not([tabindex="-1"]), input:visible:enabled:not([tabindex="-1"]), select:visible:enabled:not([tabindex="-1"]), textarea:visible:enabled:not([tabindex="-1"])').last();
                  await lastFrameControl.focus(); await lastFrameControl.press('Tab');
                  await page.waitForFunction(el => el === document.activeElement, await mobileClose.elementHandle());
                  await mobileClose.press('Shift+Tab');
                  const nativeFrame = page.frames().find(frame => frame.url().startsWith('http://127.0.0.1:{ports[2]}/'));
                  if (!nativeFrame) throw Error('missing native mobile editor');
                  await nativeFrame.waitForFunction(el => el === document.activeElement, await lastFrameControl.elementHandle());
                  const ownerUrl = nativeFrame.url();
                  await nativeFrame.evaluate(() => {{for (const href of ['/connected','/board']) {{const link = document.createElement('a'); link.href=href; document.body.append(link); link.click(); link.remove();}}}});
                  if (nativeFrame.url() !== ownerUrl) throw Error('embedded editor navigation escaped controlled record');
                  if (await mobileFrame.getByRole('link', {{name:'Dashboard',exact:true}}).isVisible()) throw Error('embedded editor exposes a second dashboard navigation');
                  await lastFrameControl.press('Escape');
                  await mobileDetail.waitFor({{state:'hidden'}});
                  await page.getByRole('button', {{name:'Tasks',exact:true}}).click();
                  await page.getByRole('button', {{name:'Beta / TASK-1: Beta work',exact:true}}).click();
                  await page.getByRole('button', {{name:'Open in owning editor',exact:true}}).click();
                  const taskFrame = page.frameLocator('iframe');
                  await taskFrame.getByRole('button', {{name:'Edit',exact:true}}).click();
                  await taskFrame.getByRole('textbox', {{name:'Title',exact:true}}).fill('Unsaved mobile task title');
                  const labels = taskFrame.getByRole('combobox', {{name:'Labels',exact:true}});
                  await labels.fill('review');
                  await labels.and(taskFrame.locator('[aria-expanded="true"]')).waitFor();
                  await labels.press('Escape');
                  await labels.and(taskFrame.locator('[aria-expanded="false"]')).waitFor();
                  if (await taskFrame.getByRole('textbox', {{name:'Title',exact:true}}).inputValue() !== 'Unsaved mobile task title') throw Error('combobox Escape discarded unsaved edits');
                  await page.getByRole('dialog', {{name:'Selected record',exact:true}}).waitFor();
                  const taskNativeFrame = page.frames().find(frame => frame.url().startsWith('http://127.0.0.1:{ports[2]}/'));
                  await taskNativeFrame.evaluate(() => {{const modal=document.createElement('div'); modal.setAttribute('role','dialog'); modal.setAttribute('aria-modal','true'); modal.setAttribute('aria-label','Fixture modal'); modal.id='fixture-modal'; modal.innerHTML='<input aria-label="Modal field">'; document.body.append(modal);}});
                  await taskFrame.getByRole('textbox', {{name:'Modal field',exact:true}}).press('Escape');
                  if (await taskFrame.getByRole('textbox', {{name:'Title',exact:true}}).inputValue() !== 'Unsaved mobile task title') throw Error('inner modal Escape discarded unsaved edits');
                  await taskNativeFrame.evaluate(() => document.getElementById('fixture-modal').remove());
                  await taskNativeFrame.evaluate(() => {{window.__originalConfirm=window.confirm; window.__confirmCalls=0; window.confirm=() => {{window.__confirmCalls++; return false;}};}});
                  await taskFrame.getByRole('button', {{name:'Close task',exact:true}}).click();
                  if (await taskFrame.getByRole('textbox', {{name:'Title',exact:true}}).inputValue() !== 'Unsaved mobile task title') throw Error('native close bypassed dirty-task confirmation');
                  if (await taskNativeFrame.evaluate(() => window.__confirmCalls) !== 1) throw Error('dirty native close did not ask for confirmation');
                  await taskNativeFrame.evaluate(() => {{window.confirm=() => true;}});
                  await taskFrame.getByRole('button', {{name:'Cancel',exact:true}}).click();
                  await taskFrame.getByRole('button', {{name:'Edit',exact:true}}).waitFor();
                  await taskNativeFrame.evaluate(() => {{window.confirm=window.__originalConfirm; delete window.__originalConfirm; delete window.__confirmCalls;}});
                  await taskFrame.getByRole('button', {{name:'Close task',exact:true}}).click();
                  await page.locator('iframe').waitFor({{state:'detached'}});
                  await page.getByRole('button', {{name:'Close record',exact:true}}).click();
                  await page.setViewportSize({{width:1280,height:720}});
                  await page.goto('{url}/connected?tab=tasks');
                  await page.getByRole('combobox', {{name:'Scope',exact:true}}).selectOption('everything');
                  await page.getByText('Second project / Project: Backlog is not enabled for this owner', {{exact:true}}).waitFor({{state:'hidden'}});
                  await page.getByRole('combobox', {{name:'Scope',exact:true}}).locator('option[value="project:{foreign}"]').waitFor({{state:'attached'}});
                  await page.getByRole('combobox', {{name:'Scope',exact:true}}).selectOption('project:{foreign}');
                  if (await page.getByRole('region', {{name:'Project board',exact:true}}).getByRole('button').count()) throw Error('completed global task was not hidden by default');
                  await page.getByRole('combobox', {{name:'Status',exact:true}}).selectOption('any');
                  await page.getByRole('button', {{name:'Second project · Project / TASK-1: Second project work',exact:true}}).waitFor();
                  await page.getByRole('button', {{name:'Documentation (1)',exact:true}}).click();
                  await page.getByRole('button', {{name:'Second project · Project / doc-1: Second project documentation',exact:true}}).click();
                  await page.getByRole('button', {{name:'Open in owning editor',exact:true}}).click();
                  const foreignFrame = page.frameLocator('iframe');
                  await foreignFrame.getByRole('button', {{name:'Edit',exact:true}}).click();
                  await foreignFrame.locator('textarea').fill('Cross-project edit in the original owner');
                  await foreignFrame.getByRole('button', {{name:'Save',exact:true}}).click();
                  await foreignFrame.getByRole('button', {{name:'Edit',exact:true}}).waitFor();
                  if (!page.url().startsWith('{url}/connected')) throw Error('global edit left the original viewer');
                  await page.getByRole('combobox', {{name:'Scope',exact:true}}).selectOption('all');
                  await page.waitForFunction(() => !location.search.includes('view=everything'));
                  await page.getByRole('combobox', {{name:'Scope',exact:true}}).locator('option[value="project:{foreign}"]').waitFor({{state:'detached'}});
                  await page.getByRole('button', {{name:/^Tasks \\(/}}).click();
                  if (await page.getByRole('combobox', {{name:'Status',exact:true}}).inputValue() !== 'any') throw Error('local all-status default was not restored');
                  await page.goto('{url}/connected?tab=tasks');
                  await page.getByRole('heading', {{name: 'Tasks', exact: true}}).waitFor();
                  await page.getByRole('button', {{name: 'Alpha / TASK-1: Alpha work', exact: true}}).waitFor();
                  await page.getByRole('button', {{name: 'Beta / TASK-1: Beta work', exact: true}}).waitFor();
                  const lastCard = page.getByRole('region', {{name:'Project board',exact:true}}).getByRole('button').last();
                  await lastCard.click();
                  const detail = page.getByRole('region', {{name:'Selected record',exact:true}});
                  await detail.waitFor();
                  const box = await detail.getByRole('heading', {{level:2}}).boundingBox();
                  if (!box || box.y < 0 || box.y >= page.viewportSize().height) throw Error('selected detail was not revealed');
                  await page.waitForFunction(el => el === document.activeElement, await detail.elementHandle());
                  await detail.press('Escape');
                  await page.waitForFunction(el => el === document.activeElement, await lastCard.elementHandle());
                  await page.getByRole('combobox', {{name: 'Scope', exact: true}}).selectOption('{alpha}');
                  const board = page.getByRole('region', {{name: 'Project board', exact: true}});
                  if (await board.getByRole('button').count() !== 1) throw Error('stream filter did not isolate ownership');
                  const context = page.getByRole('region', {{name: 'Related project and stream context', exact: true}});
                  const contextCard = context.getByRole('button', {{name: /Fixture project.*doc-1/}});
                  await contextCard.click();
                  await detail.getByRole('button', {{name: 'Alpha / TASK-1 — Alpha work', exact:true}}).click();
                  await page.waitForFunction(el => el === document.activeElement, await detail.elementHandle());
                  await detail.getByRole('button', {{name:'Close record',exact:true}}).click();
                  await page.waitForFunction(el => el === document.activeElement, await contextCard.elementHandle());
                  await page.getByRole('button', {{name: 'Documentation (1)', exact: true}}).click();
                  const card = page.getByRole('button', {{name: 'Alpha / doc-1: Alpha documentation', exact: true}});
                  await card.focus(); await card.press('Enter');
                  await page.getByRole('region', {{name: 'Selected record', exact: true}}).getByRole('heading', {{name: 'Alpha documentation', exact: true}}).waitFor();
                  await page.getByRole('region', {{name:'Selected record',exact:true}}).getByRole('heading', {{name:'Readable heading',exact:true}}).waitFor();
                  const rendered = page.getByRole('region', {{name:'Selected record',exact:true}});
                  if ((await rendered.innerText()).includes('SECTION:DESCRIPTION')) throw Error('structural markers leaked into readable detail');
                  if (await rendered.locator('img').count()) throw Error('private detail rendered remote images');
                  if (await rendered.locator('[style]').count()) throw Error('Markdown injected style attributes');
                  if (remoteRequests.length) throw Error('private detail sent tracking requests: ' + remoteRequests.join(', '));
                  if (!(await rendered.innerText()).includes('/tasks/TASK-99') || !(await rendered.innerText()).includes('./evidence.md')) throw Error('unindexed relative destinations were lost');
                  await rendered.getByRole('button', {{name:'Same owner',exact:true}}).click();
                  await rendered.getByRole('heading', {{name:'Alpha documentation',exact:true}}).waitFor();
                  const viewerTitle = await page.title();
                  await page.getByRole('button', {{name: 'Open in owning editor', exact: true}}).click();
                  const frame = page.frameLocator('iframe[title="Alpha owning editor"]');
                  await frame.getByRole('button', {{name: 'Edit', exact: true}}).click();
                  await frame.locator('textarea').fill('Owner-edited source document');
                  await frame.getByRole('button', {{name: 'Save', exact: true}}).click();
                  await frame.getByRole('button', {{name: 'Edit', exact: true}}).waitFor();
                  await frame.getByRole('button', {{name:'Edit',exact:true}}).click();
                  await frame.locator('textarea').fill('Unsaved draft retained during stale coverage');
                  await page.route('**/api/connected', route => route.fulfill({{status:503,contentType:'application/json',body:JSON.stringify({{error:'Simulated review regression'}})}}));
                  await page.getByRole('button', {{name:'Refresh',exact:true}}).click();
                  await page.getByRole('alert').filter({{hasText:'Refresh failed'}}).waitFor();
                  const iframe = page.locator('iframe[title="Alpha owning editor"]');
                  if (!await iframe.evaluate(el => Boolean(el.closest('[inert]')))) throw Error('stale editor remained interactive');
                  if (await frame.locator('textarea').inputValue() !== 'Unsaved draft retained during stale coverage') throw Error('suspension discarded the draft');
                  await page.unroute('**/api/connected');
                  await page.getByRole('button', {{name:'Refresh',exact:true}}).click();
                  await page.getByRole('alert').filter({{hasText:'Refresh failed'}}).waitFor({{state:'hidden'}});
                  if (!await iframe.evaluate(el => Boolean(el.closest('[inert]')))) throw Error('recovery silently resumed the editor');
                  await page.getByRole('button', {{name:'Resume owning editor',exact:true}}).click();
                  await page.getByRole('button', {{name:'Open in owning editor',exact:true}}).waitFor();
                  if (await iframe.evaluate(el => Boolean(el.closest('[inert]')))) throw Error('explicit resume did not restore the editor');
                  if (await frame.locator('textarea').inputValue() !== 'Unsaved draft retained during stale coverage') throw Error('resume reloaded the draft');
                  await frame.getByRole('button', {{name:'Cancel',exact:true}}).click();
                  if (await page.title() !== viewerTitle) throw Error('cross-owner editing changed the workspace viewer identity');
                  if (!page.url().includes('/connected')) throw Error('left the original scope viewer');
                  await page.getByRole('button', {{name: 'Close owning editor', exact: true}}).click();
                  if (!await page.getByRole('button', {{name:'Open in owning editor',exact:true}}).evaluate(el => el === document.activeElement)) throw Error('editor close lost focus');
                  await page.getByRole('button', {{name:'Open in owning editor',exact:true}}).click();
                  await frame.getByRole('button', {{name:'Edit',exact:true}}).waitFor();
                  await page.route('**/api/connected', route => route.fulfill({{status:503,contentType:'application/json',body:JSON.stringify({{error:'Stale close regression'}})}}));
                  await page.getByRole('button', {{name:'Refresh',exact:true}}).click();
                  await page.getByRole('alert').filter({{hasText:'Refresh failed'}}).waitFor();
                  await page.getByRole('button', {{name:'Close owning editor',exact:true}}).click();
                  await page.waitForFunction(el => el === document.activeElement, await detail.elementHandle());
                  await page.unroute('**/api/connected');
                  await page.getByRole('button', {{name:'Refresh',exact:true}}).click();
                  await page.getByRole('alert').filter({{hasText:'Refresh failed'}}).waitFor({{state:'hidden'}});
                  await page.getByRole('button', {{name: 'Close record', exact: true}}).click();
                  await card.click();
                  await page.getByRole('combobox', {{name:'Scope',exact:true}}).selectOption('{beta}');
                  await page.getByRole('button', {{name:'Close record',exact:true}}).click();
                  await page.waitForFunction(el => el === document.activeElement, await page.getByRole('combobox', {{name:'Scope',exact:true}}).elementHandle());
                  await page.getByRole('combobox', {{name:'Scope',exact:true}}).selectOption('{alpha}');
                  await page.getByRole('textbox', {{name: 'Search connected work', exact: true}}).fill('no-such-record');
                  if (await page.getByRole('region', {{name: 'Project documentation', exact: true}}).getByRole('button', {{name:/ \\/ (?:doc|decision)-/}}).count()) throw Error('search did not filter documents');
                  await page.getByRole('region', {{name:'Project documentation',exact:true}}).getByText('No matching documents', {{exact:true}}).waitFor();
                  await page.getByRole('textbox', {{name: 'Search connected work', exact: true}}).fill('');
                  await page.getByRole('button', {{name:/^Tasks \\(/}}).click();
                  await page.getByRole('button', {{name:'Board',exact:true}}).click();
                  await page.getByRole('region', {{name:'To Do column',exact:true}}).waitFor();
                  await page.getByRole('button', {{name:'List',exact:true}}).click();
                  await page.getByRole('textbox', {{name:'Search connected work',exact:true}}).fill('no-such-record');
                  await page.getByRole('status').filter({{hasText:'0 matching tasks'}}).waitFor();
                  await page.getByRole('button', {{name:'Clear filters',exact:true}}).click();
                  await page.getByRole('button', {{name:'Projects',exact:true}}).click();
                  await page.getByRole('region', {{name:'Projects',exact:true}}).getByRole('heading', {{name:'Fixture project',exact:true}}).waitFor();
                  await page.getByRole('button', {{name:'Browse tasks →',exact:true}}).click();
                  if (await page.getByRole('combobox', {{name:'Scope',exact:true}}).inputValue() !== 'all') throw Error('project card lost its scope navigation');
                  await page.getByRole('button', {{name:'Projects',exact:true}}).click();
                  await page.getByText('Browse streams', {{exact:true}}).click();
                  await page.getByRole('region', {{name:'Projects',exact:true}}).getByRole('button', {{name:'Beta',exact:true}}).click();
                  if (await page.getByRole('combobox', {{name:'Scope',exact:true}}).inputValue() !== '{beta}') throw Error('stream card lost its scope navigation');
                  await page.screenshot({{path: '{root}/connected-view.png', fullPage: true}});
                  return {{projectBoard: true, streamFilter: true, parentContext: true, documents: true, keyboard: true, search: true, embeddedOwnerEdit: true, viewerIdentityRetained: true, detailRevealAndReturn: true, staleEditorSuspendedWithDraft: true, explicitResume: true}};
                }}'''
                self.assertIn('"explicitResume":true', browser('run-code', code), 'Headless script must finish, not pause at a browser dialog')
            if native_pm:
                def policy(records, stream=None):
                    command = [sys.executable, str(fixture_bridge), 'policy', '--project-id', project, '--records', records]
                    if stream: command += ['--stream-id', stream]
                    subprocess.run(command, env=env, check=True, capture_output=True)
                policy('none', alpha)
                self.assertTrue(next(s for s in request('/api/connected?view=everything')['scopes'] if s['key'] == alpha)['disabled'])
                probe = urllib.request.Request(f'http://127.0.0.1:{ports[1]}/api/docs/doc-1', data=b'{"content":"Must not save after opt-out"}', headers={'Content-Type':'application/json'}, method='PUT')
                with self.assertRaises(urllib.error.HTTPError) as error: opener.open(probe, timeout=20)
                self.assertEqual(error.exception.code, 409)
                policy('backlog', alpha)
                policy('none')
                with opener.open(f'http://127.0.0.1:{ports[1]}/api/connected', timeout=20) as response:
                    stream_only = json.load(response)
                self.assertEqual([s['key'] for s in stream_only['scopes']], [alpha])
                stream_task = next(r for r in stream_only['records'] if r['kind'] == 'task')
                open_probe = urllib.request.Request(f'http://127.0.0.1:{ports[1]}/api/connected/open', data=json.dumps({'key':stream_task['key']}).encode(), headers={'Content-Type':'application/json'}, method='POST')
                with opener.open(open_probe, timeout=20) as response:
                    self.assertEqual(json.load(response)['url'], f'http://127.0.0.1:{ports[1]}/tasks/TASK-1')
                policy('backlog')
                policy('inherit', alpha)
                self.assertEqual(len(request('/api/connected')['scopes']), 3)
            # A foreign project archived after a card was read cannot be reopened.
            registry = json.loads((data / 'projects.json').read_text())
            next(p for p in registry['projects'] if p['id'] == foreign)['archivedAt'] = '2026-01-01'
            (data / 'projects.json').write_text(json.dumps(registry))
            self.assertNotIn(foreign, [s['key'] for s in request('/api/connected?view=everything')['scopes']])
            with self.assertRaises(urllib.error.HTTPError): request('/api/connected/open', {'key': foreign_task['key'], 'view': 'everything'})
            # Refresh reads actual owner edits, not copied cards.
            subprocess.run([os.environ['BACKLOG_TEST_BINARY'], 'task', 'edit', 'TASK-1', '--title', 'Alpha updated'], cwd=stores[alpha], env={**env, 'BACKLOG_CWD': str(stores[alpha])}, check=True, capture_output=True)
            refreshed = request('/api/connected')
            self.assertTrue(any(r['scope'] == alpha and r['title'] == 'Alpha updated' for r in refreshed['records']))
            if browser_open: self.assertTrue(any(r['scope'] == alpha and 'Owner-edited source document' in r['content'] for r in refreshed['records']))
            # Use the real serialized CLI configuration, not an in-memory prefixes shape.
            config_path = stores[alpha] / 'backlog/config.yml'
            config_path.write_text(config_path.read_text().replace('task_prefix: "task"', 'task_prefix: "CC"'))
            alpha_env = {**env, 'BACKLOG_CWD': str(stores[alpha])}
            subprocess.run([os.environ['BACKLOG_TEST_BINARY'], 'task', 'create', 'Custom prefix work', '--plain'], cwd=stores[alpha], env=alpha_env, check=True, capture_output=True)
            native_ids = [t['id'] for t in json.loads(subprocess.check_output([os.environ['BACKLOG_TEST_BINARY'], 'task', 'list', '--json'], cwd=stores[alpha], env=alpha_env, text=True))['tasks']]
            subprocess.run([os.environ['BACKLOG_TEST_BINARY'], 'doc', 'update', 'doc-1', '--content', f'# Project goal\nSupports http://127.0.0.1:{ports[1]}/tasks/1/custom-prefix-work'], cwd=stores[project], env={**env, 'BACKLOG_CWD': str(stores[project])}, check=True, capture_output=True)
            prefixed = request('/api/connected')
            aggregate_ids = [r['id'] for r in prefixed['records'] if r['scope'] == alpha and r['kind'] == 'task']
            self.assertEqual(native_ids, ['CC-1']); self.assertEqual(aggregate_ids, native_ids)
            cc = next(r for r in prefixed['records'] if r['scope'] == alpha and r['id'] == 'CC-1')
            goal = next(r for r in prefixed['records'] if r['scope'] == project and r['kind'] == 'document')
            self.assertIn(cc['key'], goal['connections'])
            # Existing owner editor navigation returns its precise URL, no copied issue.
            own = next(r for r in refreshed['records'] if r['scope'] == project and r['kind'] == 'task')
            opened = request('/api/connected/open', {'key': own['key']})
            self.assertEqual(opened['url'], url + '/tasks/TASK-1')
            stale = next(r for r in refreshed['records'] if r['scope'] == beta)
            streams[1]['archivedAt'] = '2026-01-01'; (home / 'streams.json').write_text(json.dumps({'version': 1, 'streams': streams}))
            self.assertEqual(len(request('/api/connected')['scopes']), 2)
            with self.assertRaises(urllib.error.HTTPError) as error: request('/api/connected/open', {'key': stale['key']})
            self.assertEqual(error.exception.code, 503)
            # Keep the actual alpha editor open across archive; never write real project data.
            if browser_open:
                browser('goto', url + f'/connected?scope={alpha}&tab=documents')
                browser('run-code', "async page => { await page.getByRole('button',{name:'Alpha / doc-1: Alpha documentation',exact:true}).click(); await page.getByRole('button',{name:'Open in owning editor',exact:true}).click(); await page.frameLocator('iframe').getByRole('button',{name:'Edit',exact:true}).waitFor(); return {ownerEditorOpen:true}; }")
            streams[0]['archivedAt'] = '2026-01-01'; (home / 'streams.json').write_text(json.dumps({'version': 1, 'streams': streams}))
            records_before = {str(p): p.read_bytes() for p in stores[alpha].rglob('*') if p.is_file()}
            mutations = [('PUT', '/api/docs/doc-1', {'content':'Must not save after archive'}), ('POST', '/api/tasks', {'title':'Must not create'}), ('PUT', '/api/tasks/CC-1', {'title':'Must not edit'}), ('POST','/api/tasks/CC-1/archive',{}), ('POST','/api/decisions',{'title':'Must not create'}), ('PUT','/api/config',{}), ('DELETE','/api/milestones/m-1',{}), ('POST','/api/unknown-mutation',{})]
            for method, path, body in mutations:
                req = urllib.request.Request(f'http://127.0.0.1:{ports[1]}' + path, data=json.dumps(body).encode(), headers={'Content-Type':'application/json'}, method=method)
                with self.assertRaises(urllib.error.HTTPError) as error: opener.open(req, timeout=20)
                self.assertEqual(error.exception.code, 409)
                self.assertIn('Owner is not writable', error.exception.read().decode())
            self.assertEqual({str(p): p.read_bytes() for p in stores[alpha].rglob('*') if p.is_file()}, records_before)
            if browser_open:
                browser('run-code', "async page => { await page.getByRole('button',{name:'Refresh',exact:true}).click(); await page.getByRole('status').filter({hasText:'This record or its owner is no longer available'}).waitFor(); if (!await page.locator('iframe').evaluate(el=>Boolean(el.closest('[inert]')))) throw Error('archived editor still interactive'); await page.getByRole('button',{name:'Close owning editor',exact:true}).click(); await page.waitForFunction(el=>el===document.activeElement, await page.getByRole('region',{name:'Selected record',exact:true}).elementHandle()); return {archivedEditorSuspended:true,removedOwnerCloseFocus:true}; }")
            # Restore this disposable registry to test unavailable-store mutation rejection.
            del streams[0]['archivedAt']; (home / 'streams.json').write_text(json.dumps({'version':1,'streams':streams}))
            (stores[alpha] / 'backlog/tasks').rename(stores[alpha] / 'backlog/missing-tasks')
            incomplete = request('/api/connected')
            self.assertTrue(next(s for s in incomplete['scopes'] if s['key'] == alpha)['error'])
            unavailable_req = urllib.request.Request(f'http://127.0.0.1:{ports[1]}/api/docs/doc-1', data=json.dumps({'content':'Must not write unavailable owner'}).encode(), headers={'Content-Type':'application/json'}, method='PUT')
            with self.assertRaises(urllib.error.HTTPError) as error: opener.open(unavailable_req, timeout=20)
            self.assertEqual(error.exception.code, 409)
            # Parent archival also invalidates every scope's mutation authority.
            (data / 'projects.json').write_text(json.dumps({'version':1,'projects':[{'id':project,'name':'Fixture project','mainDirectory':str(root),'archivedAt':'2026-01-01',**({'workingRecords':'backlog'} if native_pm else {})}]}))
            with self.assertRaises(urllib.error.HTTPError) as error: opener.open(unavailable_req, timeout=20)
            self.assertEqual(error.exception.code, 409)
            (home / 'streams.json').write_text('{')
            with self.assertRaises(urllib.error.HTTPError): request('/api/connected')
            if browser_open:
                browser('run-code', "async page => { await page.getByRole('button', {name: 'Refresh', exact: true}).click(); await page.getByRole('alert').filter({hasText: 'Refresh failed'}).waitFor(); return {failedSnapshotVisible: true}; }")
            (root / 'result.json').write_text(json.dumps({'http': True, 'duplicateIds': True, 'originGuards': True, 'ownerEditRefresh': True, 'guardedOwnerOpen': True, 'archiveNavigationRejected': True, 'partialCoverage': True, 'corruptRegistryRejected': True, 'nativeMutationsLifecycleGuarded': True, 'customPrefixMatchesCli': True, 'registryPMWithSharedPorts': native_pm, 'headlessUi': browser_open}))
        finally:
            if browser_open: browser('close')
            foreign_server.terminate(); alpha_server.terminate(); beta_server.terminate(); server.terminate()
            foreign_server.wait(timeout=10); alpha_server.wait(timeout=10); beta_server.wait(timeout=10); server.wait(timeout=10); server_log.close()

if __name__ == '__main__': unittest.main()
