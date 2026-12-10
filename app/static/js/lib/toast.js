import { $ } from './dom.js';
import { canAnimate, gsap, EASE } from './motion.js';

let timer;

/** Transient status message. type: 'info' | 'success' | 'error' */
export function toast(text, { type = 'info', duration = 3800 } = {}) {
  const node = $('#toast');
  if (!node) return;

  clearTimeout(timer);
  node.textContent = text;
  node.className = `toast toast--${type}`;
  node.setAttribute('role', type === 'error' ? 'alert' : 'status');
  node.hidden = false;

  if (canAnimate) {
    gsap.killTweensOf(node);
    gsap.fromTo(node,
      { opacity: 0, y: -14, scale: 0.96 },
      { opacity: 1, y: 0, scale: 1, duration: 0.35, ease: EASE.spring });
  }

  timer = setTimeout(() => {
    if (!canAnimate) { node.hidden = true; return; }
    gsap.to(node, { opacity: 0, y: -8, duration: 0.2, ease: 'power1.in', onComplete: () => { node.hidden = true; } });
  }, duration);
}
