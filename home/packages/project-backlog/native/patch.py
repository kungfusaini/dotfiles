"""Narrow pinned-source integration; fail loudly if the upstream seams change."""
from pathlib import Path
import shutil
import sys

root = Path(sys.argv[1])
source = Path(__file__).parent

def replace(path, edits):
    target = root / path
    value = target.read_text()
    for old, new in edits:
        if value.count(old) != 1:
            raise RuntimeError(f'Connected-view upstream seam changed: {path}: {old[:80]}')
        value = value.replace(old, new, 1)
    target.write_text(value)

(root / 'src/connected').mkdir(exist_ok=True)
for name in ['model.ts', 'view.ts', 'dashboard.ts', 'server.ts', 'model.test.ts']:
    shutil.copyfile(source / name, root / 'src/connected' / name)
for name in ['ConnectedWork.tsx', 'ConnectedMarkdown.tsx', 'ConnectedEditorFocus.tsx']:
    shutil.copyfile(source / name, root / 'src/web/components' / name)
styles = root / 'src/web/styles/source.css'
styles.write_text(styles.read_text() + '\n' + (source / 'connected.css').read_text())
replace('src/web/components/Layout.tsx', [
    ("import SideNavigation from './SideNavigation';", "import SideNavigation from './SideNavigation';\nimport ConnectedEditorFocus, {isConnectedEditor} from './ConnectedEditorFocus';"),
    ('<div className="h-dvh flex gap-2 overflow-hidden p-2">', '<div className="h-dvh flex gap-2 overflow-hidden p-2"><ConnectedEditorFocus />'),
    ('\tconst sideNavigation = (', '''\t// The dashboard owns its cross-project navigation; do not show misleading local counts/search.
    if (pagePath === '/connected') return <><ConnectedEditorFocus /><Outlet context={{tasks, docs, decisions, isLoading, error, onRefreshData}} /></>;

    const embeddedEditor = isConnectedEditor;
\tconst sideNavigation = embeddedEditor ? null : ('''),
    ('onOpenMenu={useDrawer ? openDrawer : undefined}', 'onOpenMenu={useDrawer && !embeddedEditor ? openDrawer : undefined}'),
])
replace('src/server/index.ts', [
    ('import indexHtml from "../web/index.html";', 'import indexHtml from "../web/index.html";\nimport {connectedRequest, validateOwnerMutation} from "../connected/server";'),
    ('"/tasks": spaIndexHtml,', '"/tasks": spaIndexHtml,\n\t\t\t\t\t"/connected": spaIndexHtml,'),
    ('// API Routes using Bun\'s native route syntax', '''// Connected routes retain the upstream host/origin guard below.
                    "/api/connected": {GET: connectedRequest},
                    "/api/connected/capabilities": {GET: connectedRequest},
                    "/api/connected/open": {POST: connectedRequest},
                    // API Routes using Bun's native route syntax'''),
    ('const rejected = rejectUntrustedBrowserRequest(req);', 'const rejected = rejectUntrustedBrowserRequest(req) ?? await validateOwnerMutation(req);'),
    ('route[method] = (req) => rejectUntrustedBrowserRequest(req) ?? handler(req);',
     'route[method] = async (req) => rejectUntrustedBrowserRequest(req) ?? await validateOwnerMutation(req) ?? handler(req);'),
])
replace('src/web/App.tsx', [
    ("import Layout from './components/Layout';", "import Layout from './components/Layout';\nimport ConnectedWork from './components/ConnectedWork';\nimport {closeConnectedEditor} from './components/ConnectedEditorFocus';"),
    ('  const closeTaskPage = () => {', '  const closeTaskPage = () => {\n    if (closeConnectedEditor()) return;'),
    ('            {taskRoutes}', '            <Route path="connected" element={<ConnectedWork />} />\n            {taskRoutes}'),
])
replace('src/web/components/SideNavigation.tsx', [
    ("const [searchError, setSearchError] = useState<string | null>(null);", """const [searchError, setSearchError] = useState<string | null>(null);
    const [connectedEnabled, setConnectedEnabled] = useState(false);
    useEffect(() => {
      const controller = new AbortController();
      fetch('/api/connected/capabilities', {signal: controller.signal, cache: 'no-store'})
        .then(r => { if (!controller.signal.aborted) setConnectedEnabled(r.ok); })
        .catch(() => {});
      return () => controller.abort();
    }, []);"""),
    ("{ path: tasksPath, label: APP_PAGES.tasks.label, Icon: Icons.Tasks, visible: sections.tasks, count: taskCountBadge },", """{ path: '/connected', label: 'Dashboard', Icon: Icons.Tasks, visible: connectedEnabled },
        { path: tasksPath, label: APP_PAGES.tasks.label, Icon: Icons.Tasks, visible: sections.tasks, count: taskCountBadge },"""),
])
