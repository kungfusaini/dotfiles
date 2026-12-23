import type {RecordItem, Snapshot} from './model';

export function matchesStatus(record: RecordItem, status: string, scopes: Snapshot['scopes']): boolean {
  if (record.kind !== 'task' || status === 'any') return true;
  if (status !== 'unfinished') return record.status === status;
  const statuses = scopes.find(s => s.key === record.scope)?.statuses ?? [];
  return !statuses.length || record.status !== statuses[statuses.length - 1];
}

export function selectRecords(snapshot: Snapshot, scope: string): {owned: RecordItem[]; context: RecordItem[]} {
  if (scope === 'everything') return {owned: snapshot.records, context: []};
  if (scope === 'all' || scope.startsWith('project:')) {
    const projectId = scope === 'all' ? snapshot.projectId : scope.slice('project:'.length);
    return {owned: snapshot.records.filter(r => r.projectId === projectId), context: []};
  }
  const owned = snapshot.records.filter(r => r.scope === scope);
  const keys = new Set(owned.map(r => r.key));
  const linked = new Set(owned.flatMap(r => r.connections));
  const context = snapshot.records.filter(r => !keys.has(r.key) && (linked.has(r.key) || r.connections.some(k => keys.has(k))));
  return {owned, context};
}
