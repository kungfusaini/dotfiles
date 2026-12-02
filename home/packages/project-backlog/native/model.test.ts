import {describe, expect, test} from 'bun:test';
import {buildSnapshot, identity, selectRecords, type Manifest, type RawScope} from './model';
import {createUrlPath, createRecordUrlPath} from '../web/utils/urlHelpers';
const project = '11111111-1111-4111-8111-111111111111';
const stream = '22222222-2222-4222-8222-222222222222';
const other = '33333333-3333-4333-8333-333333333333';
const task = (id: string, title: string, extra = '', body = '') => ({path: `${id.toLowerCase()} - ${title}.md`, content: `---\nid: ${id}\ntitle: ${title}\nstatus: To Do\nassignee: []\nlabels: []\n${extra}\n---\n${body}`});
const doc = (extra = '') => ({path: 'guides/doc-1 - Goal.md', content: `---\nid: doc-1\ntitle: Goal\ntype: specification\n---\n# A project goal\n${extra}`});
function scope(key: string, name: string, port: number): RawScope {return {key, name, projectId: project, streamId: key === project ? null : key, port, config: 'statuses: [To Do, In Progress, Done]\n', records: {task: [], document: [], decision: []}};}
function fixture(): Manifest {return {projectId: project, projectName: 'Project', currentScope: stream, scopes: [scope(project, 'Project', 17001), scope(stream, 'Alpha', 17002), scope(other, 'Beta', 17003)]};}

describe('qualified read model using upstream parsers', () => {
  test('duplicate local IDs remain separate with same-store children and prerequisites', () => {
    const raw = fixture();
    raw.scopes[0]!.records!.task.push(task('TASK-1', 'Project goal'));
    raw.scopes[1]!.records!.task.push(task('TASK-1', 'Stream goal'), task('TASK-1.1', 'Child', 'parent_task_id: TASK-1\ndependencies: [TASK-1]'));
    raw.scopes[2]!.records!.task.push(task('TASK-1', 'Other goal'));
    const snapshot = buildSnapshot(raw);
    expect(snapshot.records).toHaveLength(4);
    expect(new Set(snapshot.records.map(r => r.key)).size).toBe(4);
    expect(snapshot.records.find(r => r.title === 'Stream goal')!.children).toBe(1);
    expect(snapshot.records.find(r => r.title === 'Project goal')!.children).toBe(0);
    const child = snapshot.records.find(r => r.title === 'Child')!;
    expect(child.connections).toEqual([identity(project, stream, 'task', 'TASK-1')]);
  });
  test('project view and stream view reference the same records; linked parent/foreign context is not owned', () => {
    const raw = fixture();
    raw.scopes[0]!.records!.document.push(doc());
    raw.scopes[1]!.records!.task.push(task('TASK-1', 'Work', 'documentation: [http://127.0.0.1:17001/documentation/doc-1]\nreferences: [http://127.0.0.1:17003/tasks/TASK-1]'));
    raw.scopes[2]!.records!.task.push(task('TASK-1', 'Related'));
    const snapshot = buildSnapshot(raw);
    const view = selectRecords(snapshot, stream);
    expect(view.owned).toHaveLength(1); expect(view.context).toHaveLength(2);
    expect(selectRecords(snapshot, 'all').owned[1]).toBe(view.owned[0]);
    expect(view.owned[0]!.dependencies).toEqual([]); // a reference never invents a blocker
  });
  test('incoming project links appear as stream context; native doc paths resolve without conflating IDs', () => {
    const raw = fixture();
    raw.scopes[0]!.records!.document.push(doc('Supports http://127.0.0.1:17002/tasks/TASK-1'));
    raw.scopes[1]!.records!.document.push(doc());
    raw.scopes[1]!.records!.task.push(task('TASK-1', 'Work', 'documentation: [backlog/docs/guides/doc-1 - Goal.md]'));
    const snapshot = buildSnapshot(raw);
    expect(selectRecords(snapshot, stream).context).toHaveLength(1);
    expect(snapshot.records.find(r => r.kind === 'task')!.connections).toContain(identity(project, stream, 'document', 'doc-1'));
  });
  test('unavailable scopes, archived/missing references and foreign URLs never become empty-success or a false ready flag', () => {
    const raw = fixture();
    raw.scopes[2]!.error = 'Scope archived during read';
    raw.scopes[1]!.records!.task.push(task('TASK-1', 'Work', 'dependencies: [TASK-99]\nreferences: [http://127.0.0.1:17003/tasks/TASK-1, https://foreign.example/tasks/TASK-1]'));
    const snapshot = buildSnapshot(raw);
    expect(snapshot.scopes[2]!.error).toBeTruthy();
    const record = snapshot.records[0]!;
    expect(record.unresolved).toHaveLength(3);
    expect(record.connections).toEqual([]);
    expect(record).not.toHaveProperty('isReady');
  });
  test('duplicate identities and malformed configuration fail an entire owning scope, not a partial healthy board', () => {
    const raw = fixture();
    raw.scopes[1]!.records!.task.push(task('TASK-1', 'One'), task('TASK-1', 'Duplicate'));
    raw.scopes[2]!.config = 'statuses: invalid';
    const snapshot = buildSnapshot(raw);
    expect(snapshot.records).toHaveLength(0);
    expect(snapshot.scopes.filter(s => s.error)).toHaveLength(2);
  });
  test('links copied from native task/board/document/decision editors resolve title slugs and unprefixed IDs', () => {
    const raw = fixture();
    raw.scopes[0]!.records!.document.push(doc());
    raw.scopes[0]!.records!.decision.push({path: 'decision-1 - Choice.md', content: '---\nid: decision-1\ntitle: Choice\nstatus: accepted\n---\n## Context\nA choice'});
    raw.scopes[0]!.records!.task.push(task('TASK-1', 'Goal'));
    const paths = [createUrlPath('/tasks', 'TASK-1', 'Goal'), createUrlPath('/board', 'TASK-1', 'Goal'), createRecordUrlPath('/documentation', {id: 'doc-1', title: 'Goal'}), createRecordUrlPath('/decisions', {id: 'decision-1', title: 'Choice'})];
    raw.scopes[1]!.records!.task.push(task('TASK-1', 'Work', '', paths.map(path => `http://127.0.0.1:17001${path}`).join('\n')));
    const snapshot = buildSnapshot(raw);
    expect(selectRecords(snapshot, stream).context).toHaveLength(3);
    expect(snapshot.records.find(r => r.scope === stream)!.unresolved).toEqual([]);
  });
  test('native padded ID aliases cannot silently pick a duplicate record', () => {
    const raw = fixture();
    raw.scopes[1]!.records!.task.push(task('TASK-1', 'One'), task('TASK-001', 'Alias'));
    const snapshot = buildSnapshot(raw);
    expect(snapshot.records).toHaveLength(0);
    expect(snapshot.scopes[1]!.error).toBe('Duplicate record identity');
  });
  test('serialized native task_prefix controls files and unprefixed route aliases', () => {
    const raw = fixture();
    raw.scopes[1]!.config = 'statuses: [To Do, Done]\ntask_prefix: "CC" # native serialized key\n';
    raw.scopes[1]!.records!.task.push(task('CC-1', 'Custom work'), task('CC-1.1', 'Custom child', 'parent_task_id: CC-1\ndependencies: [CC-1]'), task('TASK-1', 'Old prefix'));
    raw.scopes[0]!.records!.document.push(doc('Supports http://127.0.0.1:17002/tasks/1/custom-work'));
    const snapshot = buildSnapshot(raw);
    expect(snapshot.records.filter(r => r.kind === 'task').map(r => r.id)).toEqual(['CC-1', 'CC-1.1']);
    expect(snapshot.records.find(r => r.kind === 'document')!.connections).toContain(identity(project, stream, 'task', 'CC-1'));
    expect(snapshot.records.find(r => r.id === 'CC-1')!.children).toBe(1);
    expect(snapshot.scopes[1]!.error).toBeUndefined();
  });
  test('invalid serialized task_prefix fails scope coverage rather than silently using TASK', () => {
    const raw = fixture(); raw.scopes[1]!.config = 'statuses: [To Do]\ntask_prefix: [CC]\n';
    expect(buildSnapshot(raw).scopes[1]!.error).toBe('Invalid task_prefix configuration');
  });
  test('original status vocabularies are not silently mapped', () => {
    const raw = fixture();
    raw.scopes[1]!.config = 'statuses: [Queued, Shipped]';
    raw.scopes[1]!.records!.task.push({...task('TASK-1', 'Work'), content: task('TASK-1', 'Work').content.replace('status: To Do', 'status: Shipped')});
    expect(buildSnapshot(raw).records[0]!.status).toBe('Shipped');
  });
});
