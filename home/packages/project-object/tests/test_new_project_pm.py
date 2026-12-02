"""Creation transactions and inherited PM policy; never create a desktop workspace."""
import json
import os
from pathlib import Path
import signal
import subprocess
import tempfile
import unittest
from unittest import mock
import uuid

from test_picker import ROOT, load_picker


class NewProjectPMTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.picker = load_picker(self.root)
        self.picker.PROJECT_BACKLOG = '/fixture/project-backlog'
        self.picker.DATA_ROOT.mkdir(parents=True)
        self.registry = {'version':1,'projects':[]}
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH, self.registry)

    def tearDown(self):
        self.tmp.cleanup()

    def mock_prepare(self, command, env, **kwargs):
        self.assertIn('prepare-project', command)
        key = command[command.index('--project-id')+1]
        self.assertFalse(any(p['id'] == key for p in self.picker.read_registry(self.picker.REGISTRY_PATH, self.picker.DATA_ROOT)[0]['projects']))
        staging = Path(command[command.index('--staging')+1])
        store = staging / 'issues/backlog'
        (store / 'tasks').mkdir(parents=True)
        (store / 'docs').mkdir()
        (store / 'config.yml').write_text('filesystem_only: true\n')

    def create(self, prepare=None):
        with mock.patch.object(self.picker, 'new_project_backlog_enabled', return_value=True), mock.patch.object(self.picker, 'live_workspace_exists', return_value=False), mock.patch.object(self.picker, 'run_record_command', side_effect=prepare or self.mock_prepare):
            return self.picker.create_project(self.registry, 'New PM project', str(self.root))

    def test_project_is_published_with_ready_store_and_no_legacy_scaffold(self):
        project = self.create()
        home = self.picker.project_home(project)
        self.assertEqual(project['workingRecords'], 'backlog')
        self.assertTrue((home / 'issues/backlog/config.yml').is_file())
        self.assertIn('project-backlog', (home / 'AGENTS.md').read_text())
        for name in ['TODO.md','NOTES.md','plans']:
            self.assertFalse((home/name).exists(), name)
        self.assertEqual(self.picker.read_registry(self.picker.REGISTRY_PATH, self.picker.DATA_ROOT)[0]['projects'], [project])
        self.picker.load_registry()
        self.assertFalse((home/'TODO.md').exists(), 'Reload must not recreate deprecated files')
        self.assertFalse((home/'NOTES.md').exists())
        self.assertEqual(list(self.picker.DATA_ROOT.glob('**/.backlog*ports*')), [])

    def test_setup_failure_and_cancellation_leave_no_published_scope(self):
        def failure(*args, **kwargs):
            self.mock_prepare(*args, **kwargs)
            raise RuntimeError('fixture PM setup failure')
        with self.assertRaisesRegex(RuntimeError, 'setup failure'): self.create(failure)
        self.assertEqual(self.picker.read_registry(self.picker.REGISTRY_PATH, self.picker.DATA_ROOT)[0]['projects'], [])
        self.assertEqual(list((self.picker.DATA_ROOT/'projects').iterdir()), [])
        def cancelled(*args, **kwargs):
            self.mock_prepare(*args, **kwargs)
            kwargs['cancellation']['requested'] = True
        previous = signal.getsignal(signal.SIGTERM)
        with self.assertRaisesRegex(RuntimeError, 'cancelled before publication'): self.create(cancelled)
        self.assertEqual(signal.getsignal(signal.SIGTERM), previous)
        self.assertEqual(list((self.picker.DATA_ROOT/'projects').iterdir()), [])

    def test_late_publication_error_preserves_complete_registered_project(self):
        original = self.picker.write_json_atomic
        def saved_then_failed(path, value):
            original(path, value)
            if path == self.picker.REGISTRY_PATH: raise RuntimeError('late publication error')
        with mock.patch.object(self.picker,'write_json_atomic',side_effect=saved_then_failed):
            project = self.create()
        self.assertEqual(self.registry['projects'],[project])
        self.assertTrue((self.picker.project_home(project)/'issues/backlog/config.yml').exists())

    def test_uncertain_publication_retains_files_for_recovery(self):
        def corrupt_then_failed(path, value):
            path.write_text('{')
            raise RuntimeError('uncertain publication')
        with mock.patch.object(self.picker,'write_json_atomic',side_effect=corrupt_then_failed):
            with self.assertRaisesRegex(RuntimeError, 'publication is uncertain'): self.create()
        homes = list((self.picker.DATA_ROOT/'projects').iterdir())
        self.assertEqual(len(homes),1)
        self.assertFalse(homes[0].name.startswith('.'))
        self.assertTrue((homes[0]/'issues/backlog/config.yml').exists())

    def test_concurrent_registration_is_preserved(self):
        other = {'id':str(uuid.uuid4()),'name':'Concurrent','mainDirectory':str(self.root)}
        def prepare_with_concurrent(*args, **kwargs):
            self.mock_prepare(*args, **kwargs)
            self.picker.write_json_atomic(self.picker.REGISTRY_PATH, {'version':1,'projects':[other]})
        project = self.create(prepare_with_concurrent)
        self.assertEqual(self.registry['projects'],[other,project])

    def test_name_claimed_during_setup_is_not_overwritten_or_deleted(self):
        other = {'id':str(uuid.uuid4()),'name':'New PM project','mainDirectory':str(self.root)}
        other_home = self.picker.project_home(other);other_home.mkdir(parents=True)
        (other_home/'sentinel').write_text('preserve concurrent owner')
        def prepare_with_collision(*args, **kwargs):
            self.mock_prepare(*args, **kwargs)
            self.picker.write_json_atomic(self.picker.REGISTRY_PATH,{'version':1,'projects':[other]})
        with self.assertRaises(ValueError):self.create(prepare_with_collision)
        self.assertEqual(self.picker.read_registry(self.picker.REGISTRY_PATH,self.picker.DATA_ROOT)[0]['projects'],[other])
        self.assertEqual((other_home/'sentinel').read_text(),'preserve concurrent owner')
        self.assertEqual(list((self.picker.DATA_ROOT/'projects').iterdir()),[other_home])

    def test_inherited_scaffold_does_not_recreate_todo_or_read_it_as_next(self):
        project = self.create()
        stream = {'id':str(uuid.uuid4()),'name':'Child'}
        self.assertTrue(self.picker.initialize_stream_home(project,stream,scope='Explore the goal',initial_tasks=['Inspect evidence']))
        home = self.picker.stream_home(project,stream)
        self.assertFalse((home/'TODO.md').exists());self.assertFalse((home/'NOTES.md').exists())
        (home/'TODO.md').write_text('# Historical\n\n## Now\n\n- Must not become active work\n')
        self.assertIsNone(self.picker.load_scope_context(project,stream)['next'])
        self.picker.initialize_stream_home(project,stream)
        self.assertIn('Must not become active', (home/'TODO.md').read_text(), 'History is preserved, not migrated/deleted')


@unittest.skipUnless(os.environ.get('BACKLOG_TEST_BINARY'), 'set BACKLOG_TEST_BINARY for real creation/provisioning')
class RealNewProjectPMTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.picker = load_picker(self.root)
        self.picker.DATA_ROOT.mkdir(parents=True)
        self.registry = {'version':1,'projects':[]}
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH,self.registry)
        self.config = self.root/'settings.json'
        self.config.write_text(json.dumps({'binary':os.environ['BACKLOG_TEST_BINARY'],'scopes':[],'projects':[],'newProjects':True,'defaultPorts':[26000,26099]}))
        self.helper = self.root/'project-backlog'
        bridge = ROOT.parent/'project-backlog/project-backlog.py'
        self.helper.write_text(f'#!{os.sys.executable}\nimport os,sys\nos.environ["PROJECT_BACKLOG_CONFIG"]={str(self.config)!r}\nos.environ["PROJECT_OBJECT_DATA_DIR"]={str(self.picker.DATA_ROOT)!r}\nos.environ["PYTHONPATH"]={str(ROOT/"lib")!r}\nos.environ["PYTHONDONTWRITEBYTECODE"]="1"\nos.execv(sys.executable,[sys.executable,{str(bridge)!r},*sys.argv[1:]])\n')
        self.helper.chmod(0o755)
        self.picker.PROJECT_BACKLOG = str(self.helper)

    def tearDown(self): self.tmp.cleanup()

    def cli(self, project, args, stream=None):
        env={**os.environ,'PROJECT_OBJECT_ID':project['id'],'PROJECT_OBJECT_STREAM_ID':stream['id'] if stream else ''}
        return subprocess.check_output([str(self.helper),*args],env=env,text=True,stderr=subprocess.PIPE,timeout=30)

    def create(self,name='New project'):
        with mock.patch.object(self.picker,'live_workspace_exists',return_value=False):
            return self.picker.create_project(self.registry,name,str(self.root))

    def test_ready_project_inherited_stream_and_connected_view_preserve_legacy_project(self):
        legacy={'id':str(uuid.uuid4()),'name':'Existing project','mainDirectory':str(self.root)}
        self.registry['projects'].append(legacy)
        with mock.patch.object(self.picker,'PROJECT_BACKLOG',None):self.picker.initialize_project_home(legacy)
        self.picker.write_json_atomic(self.picker.REGISTRY_PATH,self.registry)
        legacy_home=self.picker.project_home(legacy)
        before={str(p):p.read_bytes() for p in legacy_home.rglob('*') if p.is_file()}
        project=self.create()
        self.assertEqual(json.loads(self.cli(project,['task','list','--json']))['tasks'],[])
        self.cli(project,['enabled'])
        with mock.patch.object(self.picker,'live_workspace_exists',return_value=False):
            stream=self.picker.create_stream(project,{'version':1,'streams':[]},'Exploration',scope='Inspect the project',initial_tasks=['Inspect requirements','Agree acceptance'],use_worktree=False)
        issues=json.loads(self.cli(project,['task','list','--json'],stream))['tasks']
        self.assertEqual([t['title'] for t in issues],['Inspect requirements','Agree acceptance'])
        self.assertTrue(all(t['status']=='To Do' and not t['assignees'] for t in issues))
        snapshot=json.loads(self.cli(project,['connected-snapshot','--scope',project['id']]))
        self.assertEqual(len(snapshot['scopes']),2)
        self.assertTrue(all(not s.get('error') for s in snapshot['scopes']))
        self.assertEqual(sum(len(s['records']['task']) for s in snapshot['scopes']),2)
        for home in [self.picker.project_home(project),self.picker.stream_home(project,stream)]:
            for name in ['TODO.md','NOTES.md','plans','.git']:self.assertFalse((home/name).exists())
            self.assertFalse((home/'issues/.git').exists())
        self.assertEqual({str(p):p.read_bytes() for p in legacy_home.rglob('*') if p.is_file()},before)
        self.assertEqual(list(self.picker.DATA_ROOT.glob('**/.backlog*ports*')),[])
        self.assertEqual(self.picker.read_registry(self.picker.REGISTRY_PATH,self.picker.DATA_ROOT)[0]['projects'][0],legacy)
        # Turning off the creation default must not revoke an existing project's PM.
        config=json.loads(self.config.read_text());config['newProjects']=False;self.config.write_text(json.dumps(config))
        self.cli(project,['enabled']);self.cli(project,['enabled'],stream)
        new_legacy=self.create('Legacy default disabled')
        self.assertNotIn('workingRecords',new_legacy)
        self.assertTrue((self.picker.project_home(new_legacy)/'TODO.md').exists())

    def test_policy_configuration_failure_cannot_publish_legacy_project(self):
        before=self.picker.REGISTRY_PATH.read_bytes()
        for value in ['{','[]',json.dumps({'binary':os.environ['BACKLOG_TEST_BINARY'],'scopes':[],'newProjects':'invalid'}),json.dumps({'binary':os.environ['BACKLOG_TEST_BINARY'],'scopes':[],'newProjects':True})]:
            self.config.write_text(value)
            with self.assertRaisesRegex(RuntimeError,'Cannot determine new-project PM policy'):
                self.create()
            self.assertEqual(self.picker.REGISTRY_PATH.read_bytes(),before)
            self.assertEqual(list((self.picker.DATA_ROOT/'projects').glob('*')),[])
        self.config.unlink()
        with self.assertRaisesRegex(RuntimeError,'Cannot determine new-project PM policy'): self.create()
        self.assertEqual(self.picker.REGISTRY_PATH.read_bytes(),before)

    def test_preparation_rejects_registered_and_unsafe_targets(self):
        project=self.create()
        staging=self.picker.project_home(project).with_name(f'.{project["id"]}.creating-123-456');staging.mkdir()
        command=[str(self.helper),'prepare-project','--project-id',project['id'],'--name','Do not initialize','--staging',str(staging)]
        result=subprocess.run(command,capture_output=True,text=True,timeout=15)
        self.assertNotEqual(result.returncode,0);self.assertIn('registered project',result.stderr)
        candidate=str(uuid.uuid4())
        command[command.index('--project-id')+1]=candidate
        command[command.index('--staging')+1]=str(self.root)
        result=subprocess.run(command,capture_output=True,text=True,timeout=15)
        self.assertNotEqual(result.returncode,0);self.assertIn('canonical unpublished',result.stderr)


if __name__=='__main__':unittest.main()
