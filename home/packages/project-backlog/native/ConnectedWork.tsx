import {useCallback, useEffect, useLayoutEffect, useRef, useState} from 'react';
import {useSearchParams} from 'react-router-dom';
import type {RecordItem, Snapshot} from '../../connected/model';
import {selectRecords, matchesStatus} from '../../connected/view';
import {sortRecords, summarize, taskState} from '../../connected/dashboard';
import ConnectedMarkdown from './ConnectedMarkdown';
import ThemeToggle from './ThemeToggle';

export default function ConnectedWork() {
  const [params, setParams] = useSearchParams();
  const allProjects = params.get('view') === 'everything' || params.get('scope') === 'everything';
  const [data, setData] = useState<Snapshot | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [mobile, setMobile] = useState(() => window.matchMedia('(max-width: 700px)').matches);
  useEffect(() => {
    const media = window.matchMedia('(max-width: 700px)');
    const sync = () => setMobile(media.matches);
    media.addEventListener('change', sync); return () => media.removeEventListener('change', sync);
  }, []);
  const mobileDetail = mobile && Boolean(selected);
  const [opening, setOpening] = useState(false);
  const [editor, setEditor] = useState<{key: string; url: string; owner: string} | null>(null);
  const [editorSuspended, setEditorSuspended] = useState(false);
  const editorEpoch = useRef(0);
  const editorFrameRef = useRef<HTMLIFrameElement | null>(null);
  const detailRef = useRef<HTMLDialogElement | null>(null);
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
      if (!response.ok) throw Error(value.error || 'Dashboard unavailable');
      if (!controller.signal.aborted) {setData(value); setError('');}
    } catch (e) {if (!controller.signal.aborted) setError(e instanceof Error ? e.message : 'Refresh failed');}
    finally {if (request.current === controller) request.current = null; if (!controller.signal.aborted) setBusy(false);}
  }, [allProjects]);
  useEffect(() => {
    void refresh();
    const timer = setInterval(() => {if (document.visibilityState === 'visible') void refresh();}, 15000);
    return () => {clearInterval(timer); request.current?.abort(); request.current = null;};
  }, [refresh]);
  const updateMany = (values: Record<string, string | null>) => {
    setParams(previous => {const next = new URLSearchParams(previous); for (const [key, value] of Object.entries(values)) {if (value === null) next.delete(key); else next.set(key, value);} return next;}, {replace: true});
  };
  const update = (key: string, value: string) => updateMany({[key]: value});
  const changeScope = (value: string, nextTab?: string) => updateMany({scope: value, ...(value === 'everything' ? {view: 'everything'} : value === 'all' ? {view: null} : {}), ...(nextTab ? {tab: nextTab} : {})});
  const scope = params.get('scope') ?? (data && data.currentScope !== data.projectId ? data.currentScope : 'all');
  const tab = ['documents', 'projects', 'tasks', 'board'].includes(params.get('tab') ?? '') ? params.get('tab') === 'board' ? 'tasks' : params.get('tab')! : 'overview';
  const query = params.get('q') ?? '';
  const status = params.get('status') ?? (allProjects ? 'unfinished' : 'any');
  const focus = params.get('focus') ?? 'all';
  const layout = params.get('layout') === 'board' ? 'board' : 'list';
  const group = params.get('group') ?? 'project';
  const sort = params.get('sort') ?? 'owner';
  // Do not display a previous coverage universe as a healthy new one during a mode switch.
  const modeReady = Boolean(data && Boolean(data.allProjects) === allProjects);
  const view = data && modeReady ? selectRecords(data, scope) : {owned: [], context: []};
  const matches = (r: RecordItem) => `${r.owner} ${r.id} ${r.title} ${r.content} ${(r.labels ?? []).join(' ')} ${(r.assignee ?? []).join(' ')}`.toLowerCase().includes(query.toLowerCase());
  const searched = view.owned.filter(matches);
  const docs = searched.filter(r => r.kind !== 'task');
  const summary = summarize(view.owned, data?.scopes ?? []);
  const tasks = sortRecords(searched.filter(r => r.kind === 'task' && matchesStatus(r, status, data?.scopes ?? []) && (focus === 'all' || taskState(r, data?.scopes ?? []) === focus)), sort);
  const visibleScopes = data?.scopes.filter(s => scope === 'everything' || (scope === 'all' ? s.projectId === data.projectId : scope.startsWith('project:') ? s.projectId === scope.slice(8) : s.key === scope)) ?? [];
  const projects = [...new Map(data?.scopes.map(s => [s.projectId, s.projectName]) ?? []).entries()];
  const currentProject = scope === 'all' ? data?.projectId : scope.startsWith('project:') ? scope.slice(8) : data?.scopes.find(s => s.key === scope)?.projectId;
  const scopeName = scope === 'everything' ? 'Everything' : scope === 'all' ? data?.projectName : scope.startsWith('project:') ? projects.find(([id]) => id === currentProject)?.[1] : data?.scopes.find(s => s.key === scope)?.name;
  const context = view.context.filter(matches);
  const detail = data?.records.find(r => r.key === selected);
  const editorUnavailable = Boolean(error) || !modeReady || Boolean(editor && !data?.records.some(r => r.key === editor.key));
  useEffect(() => {
    // Keep unsaved iframe drafts mounted but inert until explicit revalidation.
    if (editorUnavailable) {editorEpoch.current++; setEditorSuspended(true); setOpening(false);}
  }, [editorUnavailable]);
  const revealDetail = () => {detailRef.current?.scrollTo({top: 0}); detailRef.current?.focus({preventScroll: true});};
  useLayoutEffect(() => {
    const dialog = detailRef.current;
    if (!selected || !dialog) return;
    // Keep one DOM subtree (and any unsaved iframe) across responsive changes.
    // Native modality contains cross-origin iframe focus and Escape as well.
    if (dialog.open) dialog.close();
    if (mobile) dialog.showModal(); else dialog.show();
    revealDetail();
  }, [selected, mobile]);
  const closeEditor = () => {editorEpoch.current++; setEditor(null); setEditorSuspended(false); setOpening(false);};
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
      if (trigger?.isConnected) {trigger.focus({preventScroll: true}); trigger.scrollIntoView({block: 'nearest'});}
      else scopeRef.current?.focus();
    });
  };
  const closeOwningEditor = () => {
    closeEditor();
    const openButton = openButtonRef.current;
    if (openButton && !openButton.disabled) openButton.focus();
    else if (detailRef.current) detailRef.current.focus();
    else scopeRef.current?.focus();
  };
  const detailControls = () => [...(detailRef.current?.querySelectorAll<HTMLElement>('button, a[href], input, select, textarea, summary, iframe, [tabindex]') ?? [])].filter(el => el.tabIndex >= 0 && !el.hasAttribute('data-focus-guard') && !el.matches(':disabled') && el.getClientRects().length && !el.closest('[inert]'));
  const focusControl = (element?: HTMLElement, edge: 'first' | 'last' = 'first') => {
    element?.focus();
    if (element === editorFrameRef.current && editor) {
      const target = new URL(editor.url).origin;
      editorFrameRef.current?.contentWindow?.postMessage({type: 'connected-focus-init', enabled: mobileDetail}, target);
      editorFrameRef.current?.contentWindow?.postMessage({type: 'connected-focus-enter', edge}, target);
    }
  };
  const focusEdge = (edge: 'first' | 'last') => {const controls = detailControls(); focusControl(edge === 'last' ? controls.at(-1) : controls[0], edge);};
  useEffect(() => {
    const frame = editorFrameRef.current;
    if (!editor || !frame) return;
    const origin = new URL(editor.url).origin;
    frame.contentWindow?.postMessage({type: 'connected-focus-init', enabled: mobileDetail && !editorUnavailable && !editorSuspended}, origin);
    const receive = (event: MessageEvent) => {
      if (event.source !== frame.contentWindow || event.origin !== origin) return;
      if (event.data?.type === 'connected-focus-key' && event.data.action === 'close') {closeOwningEditor(); return;}
      if (event.data?.type === 'connected-focus-ready') {frame.contentWindow?.postMessage({type: 'connected-focus-init', enabled: mobileDetail && !editorUnavailable && !editorSuspended}, origin); return;}
      if (!mobileDetail || editorUnavailable || editorSuspended || event.data?.type !== 'connected-focus-key') return;
      if (event.data.action === 'escape') {closeDetail(); return;}
      const controls = detailControls(), index = controls.indexOf(frame);
      if (index < 0) return;
      if (event.data.action === 'after') focusControl(controls[index + 1] ?? controls[0]);
      if (event.data.action === 'before') focusControl(controls[index - 1] ?? controls.at(-1), 'last');
    };
    window.addEventListener('message', receive); return () => window.removeEventListener('message', receive);
  }, [editor, mobileDetail, editorUnavailable, editorSuspended]);
  async function openRecord(r: RecordItem) {
    const epoch = ++editorEpoch.current;
    setOpening(true); setOpenError('');
    try {
      const response = await fetch('/api/connected/open', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({key: r.key, view: allProjects ? 'everything' : 'project'})});
      const value = await response.json();
      if (!response.ok) throw Error(value.error || 'Owner editor unavailable');
      if (epoch === editorEpoch.current) {const url = new URL(value.url); url.searchParams.set('connected-editor', '1'); url.searchParams.set('connected-parent', location.origin); setEditor({key: r.key, url: url.href, owner: r.owner}); setEditorSuspended(false);}
    } catch (e) {if (epoch === editorEpoch.current) setOpenError(e instanceof Error ? e.message : 'Open failed');}
    finally {if (epoch === editorEpoch.current) setOpening(false);}
  }
  const card = (r: RecordItem, isContext = false) => <button type="button" key={r.key} onClick={event => selectRecord(r.key, event.currentTarget)} className={`cw-task ${selected === r.key ? 'is-selected' : ''}`} aria-label={`${r.owner} / ${r.id}: ${r.title}`}>
    <span className={`cw-state cw-state-${taskState(r, data?.scopes ?? [])}`} aria-hidden="true">{r.kind === 'task' ? taskState(r, data?.scopes ?? []) === 'done' ? '✓' : '○' : '▤'}</span>
    <span className="cw-task-copy"><span className="cw-task-title">{r.title}</span><span className="cw-task-meta">{isContext ? 'Linked context · ' : ''}{r.owner} <span>· {r.id}</span>{r.dueDate && <span> · Due {r.dueDate.slice(0, 10)}</span>}{r.priority && <span> · {r.priority} priority</span>}{r.dependencies.length > 0 && <span> · {r.dependencies.length} prerequisites</span>}</span></span>
    <span className="cw-status">{r.status || r.kind}</span><span className="cw-chevron" aria-hidden="true">›</span>
  </button>;
  const showTasks = (nextStatus: string, nextFocus = 'all') => updateMany({tab: 'tasks', status: nextStatus, focus: nextFocus, q: null});
  const empty = (noun: string) => <div className="cw-empty"><strong>No matching {noun}</strong><p>Try another search or filter. Missing backlogs are listed in coverage, not counted as empty.</p><button onClick={() => updateMany({q: null, status: 'any', focus: null})}>Clear filters</button></div>;
  const grouped = new Map<string, RecordItem[]>();
  for (const r of tasks) {
    const label = group === 'status' ? r.status : group === 'owner' ? r.owner : group === 'none' ? 'All tasks' : r.projectName;
    grouped.set(label, [...(grouped.get(label) ?? []), r]);
  }
  const underway = sortRecords(summary.active.filter(matches), 'recent').slice(0, 6);
  const recent = sortRecords(summary.open.filter(r => matches(r) && !underway.some(a => a.key === r.key)), 'recent').slice(0, 7);
  const due = sortRecords(summary.open.filter(r => r.dueDate && matches(r)), 'due').slice(0, 5);
  const gaps = data?.scopes.filter(s => s.error) ?? [];
  const sectionNames: Record<string, string> = {overview: 'Overview', tasks: 'Tasks', projects: 'Projects', documents: 'Documentation'};

  return <div className="cw-shell">
    <aside className="cw-sidebar" aria-label="Dashboard navigation" inert={mobileDetail}>
      <a className="cw-brand" href="/connected?view=everything&scope=everything"><span aria-hidden="true">◈</span> Your dashboard</a>
      <p className="cw-eyebrow">WORK & LIFE</p>
      <nav className="cw-primary" aria-label="Dashboard sections">
        {['overview', 'tasks', 'projects', 'documents'].map(value => <button key={value} aria-current={tab === value ? 'page' : undefined} onClick={() => update('tab', value)}><span>{sectionNames[value]}</span>{value === 'tasks' && <span className="cw-count">({tasks.length})</span>}{value === 'documents' && <span className="cw-count">({docs.length})</span>}</button>)}
      </nav>
      <div className="cw-project-nav"><p className="cw-eyebrow">PROJECTS</p><button className={scope === 'everything' ? 'is-current' : ''} onClick={() => changeScope('everything')}>Everything</button>
        {projects.map(([id, name]) => <button key={id} className={currentProject === id ? 'is-current' : ''} onClick={() => changeScope(data?.allProjects ? `project:${id}` : 'all')}><span className="cw-project-dot" aria-hidden="true" />{name}<span className="cw-count">{summarize(data?.records.filter(r => r.projectId === id) ?? [], data?.scopes ?? []).open.length}</span></button>)}
      </div>
      <div className="cw-sidebar-footer"><a href="/board">Open local backlog ↗</a><span>Original records. One source of truth.</span></div>
    </aside>
    <main className="cw-main" aria-label="Connected work">
      <header className="cw-topbar" inert={mobileDetail}><div className="cw-mobile-brand">◈ Your dashboard</div><div className="cw-breadcrumb">{allProjects ? 'All projects' : data?.projectName ?? 'Project'}<span>/</span>{sectionNames[tab]}</div><div className="cw-top-actions"><button type="button" className="cw-refresh" onClick={() => void refresh()} disabled={busy} aria-label="Refresh">{busy ? 'Refreshing…' : '↻ Refresh'}</button><ThemeToggle /></div></header>
      <nav className="cw-mobile-tabs" aria-label="Dashboard sections mobile" inert={mobileDetail}>{['overview', 'tasks', 'projects', 'documents'].map(value => <button key={value} aria-current={tab === value ? 'page' : undefined} onClick={() => update('tab', value)}>{value === 'documents' ? 'Docs' : sectionNames[value]}</button>)}</nav>
      {error && <p role="alert" className="cw-error">Refresh failed: {error}. {data ? 'Showing stale last-known data; editing is suspended. Refresh successfully, then explicitly resume the owning editor.' : 'No coverage is available. This is not an empty project.'}</p>}
      {!data && !error && <p role="status" className="cw-loading">Loading your dashboard…</p>}
      {data && <>
        <div className="cw-page-heading" inert={mobileDetail}><div><p className="cw-eyebrow">{scopeName ?? 'Selected scope'}</p><h1>{tab === 'overview' ? 'The big picture' : sectionNames[tab]}</h1><p className="cw-subtitle">{tab === 'overview' ? 'See what’s open, what’s moving, and where to go next.' : tab === 'tasks' ? 'A readable list, connected to the original backlogs.' : tab === 'projects' ? 'Browse your projects without losing the wider picture.' : 'Plans, decisions, and context from your backlogs.'}</p></div>
          <details className="cw-coverage" aria-label="Scope coverage"><summary>{gaps.length ? `${gaps.length} backlogs unavailable` : 'Coverage up to date'} <span aria-hidden="true">⌄</span></summary><div><strong>{data.scopes.filter(s => !s.error).length} of {data.scopes.length} backlogs loaded</strong><p>Updated {new Date(data.loadedAt).toLocaleString()}. Refreshes every 15 seconds while visible.</p>{gaps.length > 0 && <ul>{gaps.map(s => <li key={s.key}>{s.projectName} / {s.streamId ? s.name : 'Project'}: {s.error}</li>)}</ul>}<p>Archived scopes, archived records and drafts are excluded. Counts describe loaded records, not priorities or your personal workload.</p></div></details>
        </div>
        <div className="cw-filters" inert={mobileDetail}><label>Scope<select ref={scopeRef} aria-label="Scope" value={scope} onChange={e => changeScope(e.target.value)}><option value="everything">Everything · all projects and streams</option><option value="all">Whole project · all streams</option>{data.allProjects ? projects.map(([id, name]) => <optgroup key={id} label={name}><option value={`project:${id}`}>{name} · all streams</option>{data.scopes.filter(s => s.projectId === id).map(s => <option key={s.key} value={s.key}>{s.streamId ? s.name : `${s.name} · Project-owned`}{s.error ? ' (unavailable)' : ''}</option>)}</optgroup>) : data.scopes.map(s => <option key={s.key} value={s.key}>{s.streamId ? s.name : `${s.name} · Project-owned`}{s.error ? ' (unavailable)' : ''}</option>)}</select></label><label className="cw-search">Search<input aria-label="Search connected work" value={query} onChange={e => update('q', e.target.value)} placeholder="Find a task, project, or document…" /></label>{query && <button className="cw-clear" onClick={() => updateMany({q: null})}>Clear search</button>}</div>
        <div className={`cw-workspace ${selected ? 'has-detail' : ''}`}>
          <div className="cw-body" inert={mobileDetail}>
            {!modeReady ? <p role="status">Loading selected coverage…</p> : <>
              {tab === 'overview' && <>
                <section className="cw-metrics" aria-label="Task overview"><button onClick={() => showTasks('unfinished')}><span>Open tasks</span><strong>{summary.open.length}</strong><small>Across loaded backlogs</small></button><button onClick={() => showTasks('unfinished', 'active')}><span>Under way</span><strong>{summary.active.length}</strong><small>Owner’s intermediate statuses</small></button><button onClick={() => showTasks('any', 'done')}><span>Completed</span><strong>{summary.done.length}</strong><small>Owner’s final status</small></button><button onClick={() => update('tab', 'projects')}><span>Projects in view</span><strong>{new Set(visibleScopes.map(s => s.projectId)).size}</strong><small>{visibleScopes.length} registered backlogs</small></button></section>
                <section className="cw-panel" aria-label="Work under way"><div className="cw-section-heading"><div><p className="cw-eyebrow">IN MOTION</p><h2>Work under way <span>{summary.active.length}</span></h2></div><button className="cw-text-link" onClick={() => showTasks('unfinished', 'active')}>View all →</button></div>{underway.length ? underway.map(r => card(r)) : <p className="cw-panel-note">{query ? 'No matching work under way.' : 'No tasks in intermediate statuses. Browse open tasks below.'}</p>}</section>
                {due.length > 0 && <section className="cw-panel" aria-label="Dated commitments"><div className="cw-section-heading"><h2>Dated commitments</h2><button className="cw-text-link" onClick={() => updateMany({tab: 'tasks', status: 'unfinished', focus: null, sort: 'due'})}>View by due date →</button></div>{due.map(r => card(r))}</section>}
                <section className="cw-panel" aria-label="Project board"><div className="cw-section-heading"><div><p className="cw-eyebrow">PICK UP THE THREAD</p><h2>Recently updated open tasks</h2></div><button className="cw-text-link" onClick={() => showTasks('unfinished')}>All open tasks →</button></div><p className="cw-panel-note">Latest recorded updates, not a recommended order. Work under way is shown above.</p>{recent.length ? recent.map(r => card(r)) : empty('open tasks')}</section>
              </>}
              {tab === 'tasks' && <><div className="cw-task-tools"><label>Status<select aria-label="Status" value={status} onChange={e => update('status', e.target.value)}><option value="unfinished">Open tasks</option><option value="any">All statuses</option>{[...new Set(visibleScopes.flatMap(s => s.statuses))].map(value => <option key={value} value={value}>{value}</option>)}</select></label><label>Show<select aria-label="Task focus" value={focus} onChange={e => update('focus', e.target.value)}><option value="all">All matching tasks</option><option value="active">Under way</option><option value="done">Completed</option><option value="open">Not yet under way</option></select></label><label>Group<select aria-label="Group tasks" value={group} onChange={e => update('group', e.target.value)}><option value="project">Project</option><option value="owner">Stream</option><option value="status">Status</option><option value="none">No grouping</option></select></label><label>Sort<select aria-label="Sort tasks" value={sort} onChange={e => update('sort', e.target.value)}><option value="owner">Project & stream</option><option value="recent">Recently updated</option><option value="due">Due date</option><option value="title">Title</option></select></label><div className="cw-view-toggle" aria-label="Task layout"><button aria-pressed={layout === 'list'} onClick={() => update('layout', 'list')}>List</button><button aria-pressed={layout === 'board'} onClick={() => update('layout', 'board')}>Board</button></div></div><div className="cw-result-count" role="status">{tasks.length} matching {tasks.length === 1 ? 'task' : 'tasks'}{query ? ` for “${query}”` : ''}<button className="cw-text-link" onClick={() => updateMany({q: null, status: 'unfinished', focus: null, group: null, sort: null})}>Reset filters</button></div><section aria-label="Project board" className={layout === 'board' ? 'cw-board' : 'cw-list'}>{(layout === 'board' ? [...new Set(tasks.map(r => r.status))].map(value => [value, tasks.filter(r => r.status === value)] as const) : [...grouped.entries()]).map(([label, records]) => <section key={label} className="cw-panel" aria-label={`${label} ${layout === 'board' ? 'column' : 'group'}`}><div className="cw-group-heading"><h2>{label}</h2><span>{records.length}</span></div>{records.map(r => card(r))}</section>)}</section>{!tasks.length && empty('tasks')}</>}
              {tab === 'projects' && <section className="cw-project-grid" aria-label="Projects">{projects.filter(([id]) => visibleScopes.some(s => s.projectId === id)).filter(([, name]) => !query || name.toLowerCase().includes(query.toLowerCase()) || searched.some(r => r.projectName === name)).map(([id, name]) => {
                const stats = summarize(data.records.filter(r => r.projectId === id), data.scopes);
                const scopes = data.scopes.filter(s => s.projectId === id);
                return <article className="cw-project-card" key={id}><span className="cw-eyebrow">{scopes.length} BACKLOGS{scopes.some(s => s.error) ? ' · PARTIAL COVERAGE' : ''}</span><h2>{name}</h2><div className="cw-project-stats"><span><strong>{stats.open.length}</strong> open</span><span><strong>{stats.active.length}</strong> under way</span><span><strong>{stats.done.length}</strong> completed</span></div><button className="cw-text-link" onClick={() => changeScope(data.allProjects ? `project:${id}` : 'all', 'tasks')}>Browse tasks →</button><details><summary>Browse streams</summary><div className="cw-streams">{scopes.map(s => <button key={s.key} onClick={() => changeScope(s.key, 'tasks')}>{s.streamId ? s.name : 'Project-owned'}{s.error ? ' · unavailable' : ''}</button>)}</div></details></article>;
              })}</section>}
              {tab === 'documents' && <section aria-label="Project documentation" className="cw-panel"><div className="cw-group-heading"><h2>Documents & decisions</h2><span>{docs.length} matching</span></div>{sortRecords(docs, 'owner').map(r => card(r))}{!docs.length && empty('documents')}</section>}
              {scope !== 'all' && scope !== 'everything' && !scope.startsWith('project:') && <section aria-label="Related project and stream context" className="cw-panel cw-context"><div className="cw-section-heading"><h2>Related project and stream context</h2></div><p className="cw-panel-note">Linked context, still owned by its original project or stream. A link does not establish a blocker.</p>{context.map(r => card(r, true))}{!context.length && <p className="cw-panel-note">No indexed links to other loaded scopes.</p>}</section>}
              <footer className="cw-footnote">Counts cover loaded backlogs only. Original statuses and ownership are preserved. No personal priority or task assignment is inferred.</footer>
            </>}
          </div>
          {selected && <dialog ref={detailRef} tabIndex={-1} role={mobileDetail ? 'dialog' : 'region'} aria-modal={mobileDetail || undefined} aria-label="Selected record" onCancel={event => {event.preventDefault(); closeDetail();}} onKeyDown={event => {if (event.key === 'Escape') {event.stopPropagation(); closeDetail();}}} className="cw-detail">
            <span className="cw-focus-guard" data-focus-guard tabIndex={mobileDetail ? 0 : -1} aria-hidden="true" onFocus={() => focusEdge('last')} />
            <div className="cw-detail-bar"><span className="cw-eyebrow">{detail?.kind ?? 'RECORD'} DETAILS</span><button onClick={closeDetail} aria-label="Close record">Close <span aria-hidden="true">×</span></button></div>
            {detail ? <><p className="cw-detail-owner">{detail.owner} / {detail.id}</p><h2>{detail.title}</h2><div className="cw-detail-properties"><span className="cw-status">{detail.status}</span>{detail.priority && <span>{detail.priority} priority</span>}{detail.dueDate && <span>Due {detail.dueDate.slice(0, 10)}</span>}{detail.assignee?.length ? <span>Assigned: {detail.assignee.join(', ')}</span> : null}{detail.updatedDate && <span>Updated {detail.updatedDate}</span>}{detail.labels?.map(label => <span key={label}>{label}</span>)}</div><button ref={openButtonRef} className="cw-edit" disabled={editorUnavailable || opening} onClick={() => void openRecord(detail)}>{opening ? 'Opening owner…' : editor?.key === detail.key && editorSuspended ? 'Resume owning editor' : 'Open in owning editor'}</button><p className="cw-edit-note">Edit the original record; changes stay with {detail.owner}. Use the outer dashboard to navigate; the embedded editor stays on this record.</p></> : <p role="status">This record or its owner is no longer available. Refresh or choose another record.</p>}
            {openError && <p role="alert" className="cw-error">{openError}</p>}
            {editor?.key === selected && <section aria-label="Owning editor" className="cw-editor"><div><strong>{editor.owner} · existing owner editor</strong><button onClick={closeOwningEditor}>Close owning editor</button></div>{(editorUnavailable || editorSuspended) && <p role="status">Owning editor suspended. Its draft is retained; refresh successfully and resume explicitly before editing.</p>}<div inert={editorUnavailable || editorSuspended} aria-hidden={editorUnavailable || editorSuspended} className={editorUnavailable || editorSuspended ? 'cw-suspended' : ''}><iframe ref={editorFrameRef} title={`${editor.owner} owning editor`} src={editor.url} onLoad={() => editorFrameRef.current?.contentWindow?.postMessage({type: 'connected-focus-init', enabled: mobileDetail && !editorUnavailable && !editorSuspended}, new URL(editor.url).origin)} /></div></section>}
            {detail && <><ConnectedMarkdown record={detail} snapshot={data} onSelect={key => selectRecord(key)} />{detail.parent && <p className="cw-panel-note">Same-store parent: {detail.parent}</p>}{detail.dependencies.length > 0 && <p className="cw-panel-note">Same-store prerequisites: {detail.dependencies.join(', ')}. No global readiness is inferred.</p>}{detail.connections.length > 0 && <section className="cw-related"><h3>Linked records</h3><p className="cw-panel-note">Context unless explicitly a same-store parent or prerequisite.</p>{detail.connections.map(key => {const linked = data.records.find(r => r.key === key); return linked && <button className="cw-text-link" key={key} onClick={() => selectRecord(key)}>{linked.owner} / {linked.id} — {linked.title}</button>;})}</section>}{detail.unresolved.length > 0 && <details className="cw-source-refs"><summary>Source references · {detail.unresolved.length} not indexed</summary><ul>{detail.unresolved.map((value, i) => <li key={i}>{value}</li>)}</ul></details>}</>}
            <span className="cw-focus-guard" data-focus-guard tabIndex={mobileDetail ? 0 : -1} aria-hidden="true" onFocus={() => focusEdge('first')} />
          </dialog>}
        </div>
      </>}
    </main>
  </div>;
}
