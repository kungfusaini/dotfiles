import type {RecordItem, Snapshot} from './model';

export function selectRecords(snapshot: Snapshot, scope: string): {owned: RecordItem[]; context: RecordItem[]} {
  if (scope === 'all') return {owned: snapshot.records, context: []};
  const owned = snapshot.records.filter(r => r.scope === scope);
  const keys = new Set(owned.map(r => r.key));
  const linked = new Set(owned.flatMap(r => r.connections));
  const context = snapshot.records.filter(r => !keys.has(r.key) && (linked.has(r.key) || r.connections.some(k => keys.has(k))));
  return {owned, context};
}
