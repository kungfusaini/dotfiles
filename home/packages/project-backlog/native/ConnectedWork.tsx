import {useCallback, useEffect, useRef, useState} from 'react';
import {useSearchParams} from 'react-router-dom';
import type {RecordItem, Snapshot} from '../../connected/model';
import {selectRecords, matchesStatus} from '../../connected/view';

export default function ConnectedWork() {
  const [params, setParams] = useSearchParams();
  const allProjects = params.get('view') === 'everything' || params.get('scope') === 'everything';
  const [data, setData] = useState<Snapshot | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState('');
  const [selected, setSelected] = useState<string | null>(null);
  const [opening, setOpening] = useState(false);
  const [editor, setEditor] = useState<{key: string; url: string; owner: string} | null>(null);
  const [editorSuspended, setEditorSuspended] = useState(false);
  const editorEpoch = useRef(0);
  const detailRef = useRef<HTMLElement | null>(null);
  const triggerRef = useRef<HTMLElement | null>(null);
  const scopeRef = useRef<HTMLSelectElement | null>(null);
  const openButtonRef = useRef<HTMLButtonElement | null>(null);
  const [openError, setOpenError] = useState('');
  const request = useRef<AbortController | null>(null);
  const refresh = useCallback(async () => {
    if (request.current) return;
    const controller = new AbortController(); request.current = controller; setBusy(true);
    try {
      const response = await fetch(`/api/connected${allProjects ? '?view=everything' : ''}`, {signal: controller.signal, cache: 'no-store'});
      const value = await response.json();
      if (!response.ok) throw Error(value.error || 'Connected view unavailable');
      if (!controller.signal.aborted) { setData(value); setError(''); }
    } catch (e) { if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Refresh failed'); }
    finally { if (request.current === controller) request.current = null; if (!controller.signal.aborted) setBusy(false); }
  }, [allProjects]);
  useEffect(() => {
    void refresh();
    const timer = setInterval(() => { if (document.visibilityState === 'visible') void refresh(); }, 15000);
    return () => { clearInterval(timer); request.current?.abort(); request.current = null; };
  }, [refresh]);
  const update = (key: string, value: string) => { const next = new URLSearchParams(params); next.set(key, value); setParams(next); };
  const scope = params.get('scope') ?? (data && data.currentScope !== data.projectId ? data.currentScope : 'all');
  const tab = params.get('tab') === 'documents' ? 'documents' : 'board';
  const view = data ? selectRecords(data, scope) : {owned: [], context: []};
  const matches = (r: RecordItem) => `${r.owner} ${r.id} ${r.title} ${r.content}`.toLowerCase().includes(query.toLowerCase());
  const status = params.get('status') ?? (allProjects ? 'unfinished' : 'any');
  const owned = view.owned.filter(r => matches(r) && matchesStatus(r, status, data?.scopes ?? []));
  const visibleScopes = data?.scopes.filter(s => scope === 'everything' || (scope === 'all' ? s.projectId === data.projectId : scope.startsWith('project:') ? s.projectId === scope.slice(8) : s.key === scope)) ?? [];
  const projects = [...new Map(data?.scopes.map(s => [s.projectId, s.projectName]) ?? []).entries()];
  const context = view.context.filter(matches);
  const detail = data?.records.find(r => r.key === selected);
  const editorUnavailable = Boolean(error) || Boolean(data && Boolean(data.allProjects) !== allProjects) || Boolean(editor && !data?.records.some(r => r.key === editor.key));
  useEffect(() => {
    // Suspend rather than destroy an iframe's unsaved draft. Recovery never silently
    // resumes it: the user explicitly revalidates with Resume owning editor.
    if (editorUnavailable) {
      editorEpoch.current++; setEditorSuspended(true); setOpening(false);
    }
  }, [editorUnavailable]);
  const revealDetail = () => {
    detailRef.current?.scrollIntoView({block: 'start'});
    detailRef.current?.focus({preventScroll: true});
  };
  useEffect(() => { if (selected) revealDetail(); }, [selected]);
  const closeEditor = () => {
    editorEpoch.current++;
    setEditor(null); setEditorSuspended(false); setOpening(false);
  };
  const selectRecord = (key: string, trigger?: HTMLElement) => {
    if (trigger) triggerRef.current = trigger;
    if (selected !== key) closeEditor();
    setSelected(key); setOpenError('');
    if (selected === key) revealDetail();
  };
  const closeDetail = () => {
    closeEditor(); setSelected(null);
    requestAnimationFrame(() => {
      const trigger = triggerRef.current;
      if (trigger?.isConnected) {
        trigger.focus({preventScroll: true}); trigger.scrollIntoView({block: 'nearest'});
      } else {
        scopeRef.current?.focus();
      }
    });
  };
  const closeOwningEditor = () => {
    closeEditor();
    const openButton = openButtonRef.current;
    if (openButton && !openButton.disabled) openButton.focus();
    else if (detailRef.current) detailRef.current.focus();
    else scopeRef.current?.focus();
  };
  const columns = [...new Set([...visibleScopes.flatMap(s => s.statuses), ...owned.filter(r => r.kind === 'task').map(r => r.status)])].filter(value => status === 'any' || (status === 'unfinished' ? owned.some(r => r.kind === 'task' && r.status === value) : value === status));
  async function openRecord(r: RecordItem) {
    const epoch = ++editorEpoch.current;
    setOpening(true); setOpenError('');
    try {
      const response = await fetch('/api/connected/open', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: r.key, view: allProjects ? 'everything' : 'project'})});
      const value = await response.json();
      if (!response.ok) throw Error(value.error || 'Owner editor unavailable');
      // Keep the workspace viewer's origin/title stable. Crossing to another owner at
      // top level would defeat the existing exact-workspace viewer retention check.
      if (epoch === editorEpoch.current) {
        setEditor({key: r.key, url: value.url, owner: r.owner}); setEditorSuspended(false);
      }
    } catch (e) { if (epoch === editorEpoch.current) setOpenError(e instanceof Error ? e.message : 'Open failed'); }
    finally { if (epoch === editorEpoch.current) setOpening(false); }
  }
  const card = (r: RecordItem, isContext = false) => <button type="button" key={r.key} onClick={event => selectRecord(r.key, event.currentTarget)} className="w-full rounded-control border border-line bg-surface p-3 text-left text-ink hover:bg-hover focus-ring" aria-label={`${r.owner} / ${r.id}: ${r.title}`}>
    <span className="block text-xs text-ink-3">{isContext ? 'Linked context · ' : ''}{r.owner} / {r.id}</span>
    <span className="block font-medium mt-1">{r.title}</span>
    <span className="block text-xs text-ink-2 mt-2">{r.kind} · {r.status}{r.parent ? ` · Parent ${r.parent}` : ''}{r.children ? ` · ${r.children} direct children` : ''}{r.dependencies.length ? ` · ${r.dependencies.length} local prerequisites` : ''}</span>
  </button>;
  return <main className="p-4 lg:p-6 space-y-5 text-ink" aria-label="Connected work">
    <header className="flex flex-wrap items-start justify-between gap-3">
      <div><h1 className="text-2xl font-semibold">Connected work</h1><p className="text-sm text-ink-2 mt-1">{allProjects ? 'All projects' : data?.projectName ?? 'Project'} · One set of records, across projects or focused on an owner.</p></div>
      <button type="button" className="rounded-control border border-line px-3 py-2 focus-ring" onClick={() => void refresh()} disabled={busy}>{busy ? 'Refreshing…' : 'Refresh'}</button>
    </header>
    {error && <p role="alert" className="border border-line rounded-control p-3">Refresh failed: {error}. {data ? 'Showing stale last-known data; editing is suspended. Refresh successfully, then explicitly resume the owning editor.' : 'No coverage is available. This is not an empty project.'}</p>}
    {data && <>
      <section aria-label="Scope coverage" className="text-sm text-ink-2">
        <p>{data.scopes.filter(s => !s.error).length} of {data.scopes.length} active {allProjects ? 'registered' : 'opted-in'} scopes loaded · {new Date(data.loadedAt).toLocaleString()} · refreshes every 15 seconds while visible.</p>
        {data.scopes.some(s => s.error) && <div role="alert"><strong>Incomplete coverage — unavailable scopes:</strong><ul>{data.scopes.filter(s => s.error).map(s => <li key={s.key}>{s.projectName} / {s.streamId ? s.name : 'Project'}: {s.error}</li>)}</ul></div>}
        <p>Archived scopes and archived records are excluded. Statuses are owner-set; local prerequisites do not prove cross-stream readiness.</p>
      </section>
      <div className="flex flex-wrap gap-3 items-end">
        <label className="text-sm">Scope<select ref={scopeRef} aria-label="Scope" value={scope} onChange={e => {const next = new URLSearchParams(params); next.set('scope', e.target.value); if (e.target.value === 'everything') next.set('view', 'everything'); else if (e.target.value === 'all') next.delete('view'); setParams(next);}} className="block bg-surface border border-line rounded-control p-2 focus-ring">
          <option value="everything">Everything · all projects and streams</option>
          <option value="all">Whole project · all streams</option>
          {data.allProjects ? projects.map(([id, name]) => <optgroup key={id} label={name}><option value={`project:${id}`}>{name} · all streams</option>{data.scopes.filter(s => s.projectId === id).map(s => <option key={s.key} value={s.key}>{s.streamId ? s.name : `${s.name} · Project-owned`}{s.error ? ' (unavailable)' : ''}</option>)}</optgroup>) : data.scopes.map(s => <option key={s.key} value={s.key}>{s.streamId ? s.name : `${s.name} · Project-owned`}{s.error ? ' (unavailable)' : ''}</option>)}
        </select></label>
        <label className="text-sm">Status<select aria-label="Status" value={status} onChange={e => update('status', e.target.value)} className="block bg-surface border border-line rounded-control p-2 focus-ring"><option value="unfinished">Unfinished · hide each owner's final status</option><option value="any">All statuses</option>{[...new Set(visibleScopes.flatMap(s => s.statuses))].map(value => <option key={value} value={value}>{value}</option>)}</select></label>
        <label className="text-sm flex-1">Search work and documentation<input aria-label="Search connected work" value={query} onChange={e => setQuery(e.target.value)} className="block w-full bg-surface border border-line rounded-control p-2 focus-ring" placeholder="Title, owner, ID or document text" /></label>
      </div>
      <nav aria-label="Connected sections" className="flex gap-2">
        <button className="border border-line rounded-control px-3 py-2 focus-ring" aria-pressed={tab === 'board'} onClick={() => update('tab', 'board')}>Board ({view.owned.filter(r => r.kind === 'task').length})</button>
        <button className="border border-line rounded-control px-3 py-2 focus-ring" aria-pressed={tab === 'documents'} onClick={() => update('tab', 'documents')}>Documentation ({view.owned.filter(r => r.kind !== 'task').length})</button>
      </nav>
      {selected && <section ref={detailRef} tabIndex={-1} aria-label="Selected record" onKeyDown={event => {if (event.key === 'Escape') {event.stopPropagation(); closeDetail();}}} className="border border-line rounded-control bg-surface p-4 space-y-3 focus-ring">
        <button className="border border-line rounded-control px-3 py-1 focus-ring" onClick={closeDetail}>Close record</button>
        {detail ? <>
          <h2 className="text-xl font-semibold">{detail.title}</h2><p>{detail.owner} / {detail.id} · {detail.kind} · {detail.status}</p>
          <button ref={openButtonRef} className="border border-line rounded-control px-3 py-2 focus-ring" disabled={editorUnavailable || opening} onClick={() => void openRecord(detail)}>{opening ? 'Opening owner…' : editor?.key === detail.key && editorSuspended ? 'Resume owning editor' : 'Open in owning editor'}</button>
        </> : <p role="status">This record or its owner is no longer available. Refresh or choose another record.</p>}
        {openError && <p role="alert">{openError}</p>}
        {editor?.key === selected && <section aria-label="Owning editor" className="space-y-2">
          <div className="flex gap-3 items-center"><strong>{editor.owner} · existing owner editor</strong><button className="border border-line rounded-control px-3 py-1 focus-ring" onClick={closeOwningEditor}>Close owning editor</button></div>
          {(editorUnavailable || editorSuspended) && <p role="status">Owning editor suspended. Its draft is retained; refresh successfully and resume explicitly before editing.</p>}
          <div inert={editorUnavailable || editorSuspended} aria-hidden={editorUnavailable || editorSuspended} className={editorUnavailable || editorSuspended ? 'opacity-50 pointer-events-none' : ''}>
            <iframe title={`${editor.owner} owning editor`} src={editor.url} className="w-full border border-line rounded-control" style={{height: '75vh'}} />
          </div>
        </section>}
        {detail && <>
          {detail.parent && <p>Same-store parent: {detail.parent}</p>}
          {detail.dependencies.length > 0 && <p>Same-store prerequisites: {detail.dependencies.join(', ')}. No global readiness is inferred.</p>}
          {detail.connections.length > 0 && <div><h3 className="font-semibold">Linked records (context unless explicitly a native parent/prerequisite)</h3><ul>{detail.connections.map(key => {const linked = data.records.find(r => r.key === key); return linked && <li key={key}><button className="underline text-left focus-ring" onClick={() => selectRecord(key)}>{linked.owner} / {linked.id} — {linked.title}</button></li>;})}</ul></div>}
          {detail.unresolved.length > 0 && <div><h3 className="font-semibold">Unindexed or unavailable references</h3><ul className="break-words">{detail.unresolved.map((value, i) => <li key={i}>{value}</li>)}</ul></div>}
          <pre className="whitespace-pre-wrap break-words font-sans text-sm border-t border-line pt-3">{detail.content}</pre>
        </>}
      </section>}
      {tab === 'board' ? <section aria-label="Project board" className="flex gap-4 overflow-x-auto pb-3">
        {columns.map(status => <section key={status} aria-label={`${status} column`} className="min-w-72 w-80 shrink-0 space-y-2">
          <h2 className="font-semibold">{status} ({owned.filter(r => r.kind === 'task' && r.status === status).length})</h2>
          {owned.filter(r => r.kind === 'task' && r.status === status).map(r => card(r))}
        </section>)}
      </section> : <section aria-label="Project documentation" className="grid gap-3 lg:grid-cols-2">{owned.filter(r => r.kind !== 'task').map(r => card(r))}</section>}
      {owned.filter(r => tab === 'board' ? r.kind === 'task' : r.kind !== 'task').length === 0 && <p>No matching owned {tab === 'board' ? 'work' : 'documents'} in loaded scopes. Check coverage above.</p>}
      {scope !== 'all' && scope !== 'everything' && !scope.startsWith('project:') && <section aria-label="Related project and stream context" className="space-y-3 border-t border-line pt-4"><h2 className="text-lg font-semibold">Related project and stream context</h2><p className="text-sm text-ink-2">Incoming and outgoing links to this scope. These records remain with their owners and are not counted as this stream's work. Untyped links do not establish parenthood or blockers.</p><div className="grid gap-3 lg:grid-cols-2">{context.map(r => card(r, true))}</div>{!context.length && <p>No indexed links to other loaded scopes. Missing or unindexed references appear in record detail.</p>}</section>}
    </>}
  </main>;
}
