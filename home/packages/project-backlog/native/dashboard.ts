import type {RecordItem, Snapshot} from './model';
import {canonicalTaskId} from '../utils/task-id';
import {documentIdKey} from '../utils/document-id';
import {decisionIdKey} from '../utils/decision-id';
import {taskRouteOf} from '../web/lib/task-links';

// Summaries use owning configuration, never a guessed universal status vocabulary.
export function taskState(record: RecordItem, scopes: Snapshot['scopes']): 'open' | 'active' | 'done' {
  const statuses = scopes.find(s => s.key === record.scope)?.statuses ?? [];
  if (statuses.length && record.status === statuses.at(-1)) return 'done';
  if (statuses.length > 2 && statuses.slice(1, -1).includes(record.status)) return 'active';
  return 'open';
}
export function summarize(records: RecordItem[], scopes: Snapshot['scopes']) {
  const tasks = records.filter(r => r.kind === 'task');
  return {open: tasks.filter(r => taskState(r, scopes) !== 'done'), active: tasks.filter(r => taskState(r, scopes) === 'active'), done: tasks.filter(r => taskState(r, scopes) === 'done')};
}
export function sortRecords(records: RecordItem[], sort: string): RecordItem[] {
  return [...records].sort((a, b) => {
    if (sort === 'title') return a.title.localeCompare(b.title, undefined, {numeric: true});
    if (sort === 'due') return (a.dueDate || '9999').localeCompare(b.dueDate || '9999') || a.title.localeCompare(b.title);
    if (sort === 'recent') return (b.updatedDate || b.createdDate || '').localeCompare(a.updatedDate || a.createdDate || '') || a.title.localeCompare(b.title);
    return a.projectName.localeCompare(b.projectName) || a.owner.localeCompare(b.owner) || a.id.localeCompare(b.id, undefined, {numeric: true});
  });
}
export function displayContent(content: string): string {
  // Hide only Backlog's known structural markers, not arbitrary HTML/prose.
  return content.replace(/<!--\s*(?:SECTION:[A-Z_]+:(?:BEGIN|END)|AC:(?:BEGIN|END)|DOD:(?:BEGIN|END))\s*-->/g, '').trim();
}
export function localRecordLink(snapshot: Snapshot, record: RecordItem, href: string): RecordItem | undefined {
  const known = record.resolvedLinks?.find(link => link.href === href);
  if (known) return snapshot.records.find(r => r.key === known.key);
  // Relative native routes belong only to the selected record's owner, not the viewer's store.
  if (!href.startsWith('/') || href.startsWith('//')) return undefined;
  const path = href.split(/[?#]/)[0]!;
  const task = taskRouteOf(path);
  const other = path.match(/^\/(documentation|decisions)\/([^/]+)(?:\/[^/]+)?\/?$/i);
  if (!task && !other) return undefined;
  try {
    return snapshot.records.find(r => {
      if (r.scope !== record.scope || r.projectId !== record.projectId) return false;
      if (task) return r.kind === 'task' && canonicalTaskId(r.id).toLowerCase() === canonicalTaskId(task.taskId, r.id.split('-')[0]).toLowerCase();
      const id = decodeURIComponent(other![2]!);
      return other![1]!.toLowerCase() === 'documentation' ? r.kind === 'document' && documentIdKey(r.id) === documentIdKey(id) : r.kind === 'decision' && decisionIdKey(r.id) === decisionIdKey(id);
    });
  } catch { return undefined; }
}
