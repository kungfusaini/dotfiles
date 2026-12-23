import {useEffect} from 'react';

// Freeze explicit embedding context for this document, including SPA navigation.
// No persistence, record data, credentials or wildcard postMessage targets.
const context = (() => {
  if (typeof window === 'undefined' || window.parent === window) return null;
  const params = new URLSearchParams(location.search);
  if (params.get('connected-editor') !== '1') return null;
  try {
    const parent = new URL(params.get('connected-parent') ?? '');
    return parent.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(parent.hostname) ? {parent: parent.origin} : null;
  } catch {return null;}
})();
export const isConnectedEditor = Boolean(context);
export function closeConnectedEditor(): boolean {
  if (!context) return false;
  window.parent.postMessage({type: 'connected-focus-key', action: 'close'}, context.parent);
  return true;
}

// The controlled native editor cooperates across origins using keyboard messages
// only. Ordinary editors remain unchanged; inner controls get first refusal.
export default function ConnectedEditorFocus() {
  useEffect(() => {
    if (!context) return;
    let enabled = false;
    const controls = () => [...document.querySelectorAll<HTMLElement>('button, a[href], input, select, textarea, summary, [tabindex]')].filter(el => el.tabIndex >= 0 && !el.matches(':disabled') && el.getClientRects().length && !el.closest('[inert]'));
    const receive = (event: MessageEvent) => {
      if (event.source !== window.parent || event.origin !== context.parent || !event.data || typeof event.data !== 'object') return;
      if (event.data.type === 'connected-focus-init' && typeof event.data.enabled === 'boolean') enabled = event.data.enabled;
      if (enabled && event.data.type === 'connected-focus-enter') {
        const elements = controls();
        if (event.data.edge === 'last') elements.at(-1)?.focus();
        else if (event.data.edge === 'first') elements[0]?.focus();
      }
    };
    const keydown = (event: KeyboardEvent) => {
      if (!enabled || event.defaultPrevented || document.querySelector('dialog:modal, [role="dialog"][aria-modal="true"]')) return;
      let action = '';
      if (event.key === 'Escape') action = 'escape';
      if (event.key === 'Tab') {
        const elements = controls(), active = document.activeElement;
        if (event.shiftKey && active === elements[0]) action = 'before';
        if (!event.shiftKey && active === elements.at(-1)) action = 'after';
      }
      if (action) {event.preventDefault(); event.stopPropagation(); window.parent.postMessage({type: 'connected-focus-key', action}, context.parent);}
    };
    const navigate = (event: MouseEvent) => {
      const anchor = (event.target as Element | null)?.closest('a[href]');
      if (!anchor) return;
      try {
        const target = new URL(anchor.getAttribute('href') ?? '', location.href);
        if (target.origin === location.origin && target.pathname === location.pathname && target.search === location.search) return;
      } catch { /* Keep malformed destinations inert too. */ }
      // This iframe edits the selected original record, not a second dashboard.
      event.preventDefault(); event.stopPropagation();
    };
    window.addEventListener('message', receive); document.addEventListener('keydown', keydown);
    document.addEventListener('click', navigate, true);
    window.parent.postMessage({type: 'connected-focus-ready'}, context.parent);
    return () => {window.removeEventListener('message', receive); document.removeEventListener('keydown', keydown); document.removeEventListener('click', navigate, true);};
  }, []);
  return null;
}
