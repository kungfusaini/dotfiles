import { parse as parseYaml } from 'yaml';
import { parseTask, parseDocument, parseDecision } from '../markdown/parser';
import {canonicalTaskId, isValidTaskId} from '../utils/task-id';
import {documentIdKey} from '../utils/document-id';
import {decisionIdKey} from '../utils/decision-id';
import {taskRouteOf} from '../web/lib/task-links';

export type Kind = 'task' | 'document' | 'decision';
export type RawScope = { key: string; projectId: string; streamId: string | null; name: string; projectName?: string; disabled?: boolean; port?: number; store?: string; error?: string; config?: string; records?: Record<Kind, {path: string; content: string}[]> };
export type Manifest = { projectId: string; projectName: string; currentScope: string; allProjects?: boolean; scopes: RawScope[] };
export type RecordItem = { key: string; scope: string; projectId: string; projectName: string; owner: string; kind: Kind; id: string; title: string; status: string; content: string; priority?: string; dueDate?: string; assignee?: string[]; labels?: string[]; createdDate?: string; updatedDate?: string; resolvedLinks?: {href: string; key: string}[]; parent?: string; dependencies: string[]; links: string[]; connections: string[]; unresolved: string[]; children: number };
export type Snapshot = { projectId: string; projectName: string; currentScope: string; allProjects?: boolean; loadedAt: string; scopes: {key: string; projectId: string; projectName: string; name: string; streamId: string | null; error?: string; disabled?: boolean; statuses: string[]}[]; records: RecordItem[] };
export const identity = (project: string, scope: string, kind: Kind, id: string) => JSON.stringify([project, scope, kind, kind === 'task' ? canonicalTaskId(id).toLowerCase() : kind === 'document' ? documentIdKey(id) : decisionIdKey(id)]);

// No second tracker/parser: use upstream Markdown parsing on bounded no-follow bytes
// provided by the bridge, never open arbitrary paths in this read model.
export function buildSnapshot(manifest: Manifest): Snapshot {
  const records: RecordItem[] = [];
  const scopes: Snapshot['scopes'] = [];
  const taskPrefixes = new Map<string, string>();
  for (const raw of manifest.scopes) {
    const projectName = raw.projectName ?? manifest.projectName;
    const scope = {key: raw.key, projectId: raw.projectId, projectName, name: raw.name, streamId: raw.streamId, statuses: [] as string[], error: raw.error, disabled: raw.disabled};
    scopes.push(scope);
    if (raw.error) continue;
    const owned: RecordItem[] = [];
    try {
      // YAML uses task_prefix; prefixes.task is the upstream *parsed* object shape,
      // not what its serializer writes to disk. Keep the raw/native boundary explicit.
      const config = parseYaml(raw.config ?? '') as { statuses?: unknown; task_prefix?: unknown };
      if (!config || !Array.isArray(config.statuses) || !config.statuses.length || !config.statuses.every(s => typeof s === 'string')) throw Error('Invalid status configuration');
      scope.statuses = config.statuses;
      const taskPrefix = config.task_prefix ?? 'task';
      if (typeof taskPrefix !== 'string' || !taskPrefix) throw Error('Invalid task_prefix configuration');
      taskPrefixes.set(raw.key, taskPrefix);
      const seen = new Set<string>();
      for (const kind of ['task', 'document', 'decision'] as Kind[]) {
        for (const file of raw.records?.[kind] ?? []) {
          // Follow upstream filename conventions; README/other notes are not records.
          const prefix = kind === 'task' ? taskPrefix : kind === 'document' ? 'doc' : 'decision';
          if (!file.path.split('/').at(-1)?.toLowerCase().startsWith(prefix.toLowerCase() + '-')) continue;
          const item = kind === 'task' ? parseTask(file.content) : kind === 'document' ? parseDocument(file.content) : parseDecision(file.content);
          if (!item.id || !item.title || (kind === 'task' ? !isValidTaskId(item.id) : !(kind === 'document' ? documentIdKey(item.id) : decisionIdKey(item.id)))) throw Error('Malformed record identity');
          if (!file.path.split('/').at(-1)?.toLowerCase().startsWith(item.id.toLowerCase() + ' ' ) && file.path.split('/').at(-1)?.toLowerCase() !== item.id.toLowerCase() + '.md') throw Error('Record filename/identity mismatch');
          const key = identity(raw.projectId, raw.key, kind, item.id);
          if (seen.has(key)) throw Error('Duplicate record identity');
          seen.add(key);
          const task = kind === 'task' ? parseTask(file.content) : undefined;
          const content = item.rawContent ?? '';
          const links = [...(task?.references ?? []), ...(task?.documentation ?? []), ...(content.match(/https?:\/\/[^\s<>"\])]+/g) ?? [])];
          owned.push({key, scope: raw.key, projectId: raw.projectId, projectName, owner: raw.streamId ? (manifest.allProjects ? `${projectName} · ${raw.name}` : raw.name) : `${projectName} · Project`, kind, id: item.id, title: item.title,
            status: 'status' in item ? String(item.status) : 'type' in item ? String(item.type) : '', content,
            priority: task?.priority, dueDate: task?.dueDate, assignee: task?.assignee, labels: task?.labels,
            createdDate: 'createdDate' in item ? item.createdDate : item.date, updatedDate: 'updatedDate' in item ? item.updatedDate : undefined,
            resolvedLinks: [], parent: task?.parentTaskId, dependencies: task?.dependencies ?? [], links: [...new Set(links)], connections: [], unresolved: [], children: 0});
        }
      }
      records.push(...owned);
    } catch (error) { scope.error = error instanceof Error ? error.message : 'Unreadable scope'; }
  }
  const index = new Map(records.map(r => [r.key, r]));
  const connect = (r: RecordItem, key: string, label: string) => {
    if (index.has(key)) { r.connections.push(key); r.resolvedLinks?.push({href: label, key}); }
    else r.unresolved.push(label);
  };
  for (const r of records) {
    if (r.parent) connect(r, identity(r.projectId, r.scope, 'task', r.parent), `Parent ${r.parent} unavailable`);
    for (const dep of r.dependencies) connect(r, identity(r.projectId, r.scope, 'task', dep), `Prerequisite ${dep} unavailable`);
    for (const link of r.links) {
      if (/^https?:/.test(link)) {
        let url: URL;
        try { url = new URL(link); } catch { r.unresolved.push(link); continue; }
        // Ports are navigation aliases only. They never establish ownership by themselves:
        // resolve only a unique current-project configured reservation, never fetch a URL.
        const owners = manifest.scopes.filter(s => s.port && String(s.port) === url.port);
        const taskRoute = taskRouteOf(url.pathname);
        const recordRoute = url.pathname.match(/^\/(documentation|decisions)\/([^/]+)(?:\/[^/]+)?\/?$/i);
        if (url.protocol !== 'http:' || url.username || url.password || !['127.0.0.1', 'localhost'].includes(url.hostname) || owners.length !== 1 || (!taskRoute && !recordRoute)) { r.unresolved.push(link); continue; }
        const kind: Kind = taskRoute ? 'task' : recordRoute![1]!.toLowerCase() === 'documentation' ? 'document' : 'decision';
        try {
          const id = taskRoute ? canonicalTaskId(taskRoute.taskId, taskPrefixes.get(owners[0]!.key)) : decodeURIComponent(recordRoute![2]!);
          connect(r, identity(owners[0]!.projectId, owners[0]!.key, kind, id), link);
        } catch { r.unresolved.push(link); }
      } else {
        // Native same-store Documentation paths: match the exact record filename, not a bare
        // guessed ID embedded in a foreign path. Other references remain visible unindexed.
        const raw = manifest.scopes.find(s => s.key === r.scope);
        const doc = raw?.records?.document.find(d => link === `backlog/docs/${d.path}` || link === `docs/${d.path}` || Boolean(raw.store && link === `${raw.store}/backlog/docs/${d.path}`));
        if (doc) connect(r, identity(r.projectId, r.scope, 'document', parseDocument(doc.content).id), link);
        else r.unresolved.push(link);
      }
    }
    r.connections = [...new Set(r.connections)];
    r.unresolved = [...new Set(r.unresolved)];
  }
  for (const r of records) if (r.parent) { const parent = index.get(identity(r.projectId, r.scope, 'task', r.parent)); if (parent) parent.children++; }
  return {projectId: manifest.projectId, projectName: manifest.projectName, currentScope: manifest.currentScope, allProjects: manifest.allProjects, loadedAt: new Date().toISOString(), scopes, records};
}

export {selectRecords} from './view';
