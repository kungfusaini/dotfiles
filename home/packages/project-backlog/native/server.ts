import { buildSnapshot, type Manifest, type Snapshot } from './model';

const headers = {'Cache-Control': 'no-store', 'Content-Type': 'application/json'};
export function connectedEnabled() { return Boolean(process.env.PROJECT_BACKLOG_BRIDGE && process.env.PROJECT_BACKLOG_SCOPE); }
async function bridge(command: string, extra: string[] = []): Promise<any> {
  if (!connectedEnabled()) throw Error('Connected views require an attached Project Object server');
  const child = Bun.spawn([process.env.PROJECT_BACKLOG_BRIDGE!, command, '--scope', process.env.PROJECT_BACKLOG_SCOPE!, ...extra], {stdout: 'pipe', stderr: 'pipe'});
  const timer = setTimeout(() => child.kill(), command === 'connected-open' ? 55000 : 20000);
  try {
    const [stdout, stderr, code] = await Promise.all([new Response(child.stdout).text(), new Response(child.stderr).text(), child.exited]);
    if (code !== 0) throw Error(stderr.trim() || 'Scope bridge failed');
    if (stdout.length > 64 * 1024 * 1024) throw Error('Connected snapshot exceeds its size limit');
    return JSON.parse(stdout);
  } finally { clearTimeout(timer); }
}
// Apply to native owner API writes too, not merely opening an aggregate card.
// A live server/iframe is not proof that its project/stream is still writable.
export async function validateOwnerMutation(req: Request): Promise<Response | undefined> {
  if (!connectedEnabled() || ['GET', 'HEAD', 'OPTIONS'].includes(req.method)) return undefined;
  try {
    await bridge('connected-validate');
    return undefined;
  } catch (error) {
    return new Response(JSON.stringify({error: `Owner is not writable: ${error instanceof Error ? error.message : 'scope validation failed'}`}), {status: 409, headers});
  }
}
const pending = new Map<boolean, Promise<Snapshot>>();
export async function connectedSnapshot(allProjects = false): Promise<Snapshot> {
  // Coalesce only equivalent polls; project-local requests never receive global data.
  let request = pending.get(allProjects);
  if (!request) {
    request = bridge('connected-snapshot', allProjects ? ['--all-projects'] : []).then((raw: Manifest) => buildSnapshot(raw)).finally(() => { pending.delete(allProjects); });
    pending.set(allProjects, request);
  }
  return request;
}
export async function connectedRequest(req: Request): Promise<Response> {
  if (!connectedEnabled()) return new Response(JSON.stringify({error: 'Connected views are not enabled'}), {status: 404, headers});
  try {
    if (new URL(req.url).pathname.endsWith('/capabilities')) return new Response(JSON.stringify({enabled: true}), {headers});
    if (req.method === 'GET') return new Response(JSON.stringify(await connectedSnapshot(new URL(req.url).searchParams.get('view') === 'everything')), {headers});
    const body = await req.json() as {key?: unknown; view?: unknown};
    if (typeof body.key !== 'string' || body.key.length > 1000) throw Error('Invalid record identity');
    // Re-read on explicit open; a stale card cannot route to another owner after archive.
    const extra = body.view === 'everything' ? ['--all-projects'] : [];
    const snapshot = buildSnapshot(await bridge('connected-snapshot', extra));
    const record = snapshot.records.find(r => r.key === body.key);
    if (!record) throw Error('Record is missing or its owner is unavailable/archived');
    const owner = await bridge('connected-open', ['--target', record.scope, ...extra]);
    const path = record.kind === 'task' ? 'tasks' : record.kind === 'document' ? 'documentation' : 'decisions';
    return new Response(JSON.stringify({url: `${owner.origin}/${path}/${encodeURIComponent(record.id)}`}), {headers});
  } catch (error) {
    return new Response(JSON.stringify({error: error instanceof Error ? error.message : 'Connected view failed'}), {status: 503, headers});
  }
}
