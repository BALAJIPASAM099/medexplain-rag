/* Accessible modal: focus is trapped inside and returned on close, Escape and
   the backdrop dismiss it, and page scroll is held while it is open. */
import { $, $$ } from '../lib/dom.js';
import { canAnimate, gsap, EASE, getLenis } from '../lib/motion.js';

const FOCUSABLE = 'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), summary, [tabindex]:not([tabindex="-1"])';

export function createModal(root) {
  const panel = $('.modal-panel', root);
  const backdrop = $('.modal-backdrop', root);
  let returnFocus = null;
  let onClose = null;

  const isOpen = () => !root.hidden;

  function open({ onClosed } = {}) {
    returnFocus = document.activeElement;
    onClose = onClosed || null;
    root.hidden = false;
    document.documentElement.style.overflow = 'hidden';
    getLenis()?.stop();

    if (canAnimate) {
      gsap.fromTo(backdrop, { opacity: 0 }, { opacity: 1, duration: 0.2, ease: 'power1.out' });
      gsap.fromTo(panel,
        { opacity: 0, y: 24, scale: 0.96 },
        { opacity: 1, y: 0, scale: 1, duration: 0.42, ease: EASE.spring });
    }
    (panel.querySelector('[data-autofocus]') || panel.querySelector(FOCUSABLE))?.focus();
  }

  function close() {
    if (!isOpen()) return;
    const finish = () => {
      root.hidden = true;
      document.documentElement.style.overflow = '';
      getLenis()?.start();
      returnFocus?.focus?.();
      onClose?.();
    };
    if (!canAnimate) { finish(); return; }
    gsap.to(backdrop, { opacity: 0, duration: 0.18, ease: 'power1.in' });
    gsap.to(panel, { opacity: 0, y: 14, scale: 0.98, duration: 0.18, ease: 'power1.in', onComplete: finish });
  }

  root.addEventListener('click', (event) => {
    if (event.target.closest('[data-close]')) close();
  });

  document.addEventListener('keydown', (event) => {
    if (!isOpen()) return;
    if (event.key === 'Escape') { event.preventDefault(); close(); return; }
    if (event.key !== 'Tab') return;

    const focusable = $$(FOCUSABLE, panel).filter((node) => node.offsetParent !== null);
    if (!focusable.length) return;
    const first = focusable[0];
    const last = focusable.at(-1);
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  });

  return { open, close, isOpen };
}
