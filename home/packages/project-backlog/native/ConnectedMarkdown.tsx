import MDEditor from '@uiw/react-md-editor';
import type {RecordItem, Snapshot} from '../../connected/model';
import {displayContent, localRecordLink} from '../../connected/dashboard';

function treatHtmlAsText(this: {data(): object}) {
  const settings: {micromarkExtensions?: unknown[]} = this.data();
  settings.micromarkExtensions ??= [];
  settings.micromarkExtensions.push({disable: {null: ['htmlFlow', 'htmlText']}});
}
const plugins = [treatHtmlAsText];
// UIW's default rehype-attr runs even with HTML tokenization disabled. Strip
// injected attributes after its plugins, before React sees any nodes/styles.
function stripUnsafeProperties() {
  const allowed = new Set(['id', 'className', 'href', 'title', 'alt', 'checked', 'disabled', 'type', 'role', 'ariaHidden', 'ariaLabel', 'tabIndex', 'align']);
  return (tree: unknown) => {
    const visit = (node: unknown) => {
      if (!node || typeof node !== 'object') return;
      const element = node as {properties?: Record<string, unknown>; children?: unknown[]};
      if (element.properties) for (const key of Object.keys(element.properties)) if (!allowed.has(key)) delete element.properties[key];
      element.children?.forEach(visit);
    };
    visit(tree);
  };
}
const safePlugins = [stripUnsafeProperties];

export default function ConnectedMarkdown({record, snapshot, onSelect}: {record: RecordItem; snapshot: Snapshot; onSelect: (key: string) => void}) {
  return <div className="cw-markdown"><MDEditor.Markdown source={displayContent(record.content)} remarkPlugins={plugins} rehypePlugins={safePlugins} disableCopy
    components={{
      a: ({href, children, node: _node, ...props}) => {
        if (href?.startsWith('#')) return props['aria-hidden'] ? null : <a {...props} href={href}>{children}</a>;
        const linked = href ? localRecordLink(snapshot, record, href) : undefined;
        if (linked) return <button className="cw-text-link" onClick={() => onSelect(linked.key)}>{children}</button>;
        // Never retarget an unresolved owner-relative link into the viewer's local store.
        if (!href || !/^https?:\/\//i.test(href)) return <span title="Unindexed reference; destination preserved without navigation">{children}{href && <small className="cw-muted"> ({href})</small>}</span>;
        return <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>;
      },
      // Viewing a private task must not send remote image/tracking requests.
      img: ({alt}) => <span className="cw-muted">[Image: {alt || 'see original record'}]</span>,
      input: ({checked}) => <input type="checkbox" disabled checked={Boolean(checked)} readOnly />,
    }}
  /></div>;
}
