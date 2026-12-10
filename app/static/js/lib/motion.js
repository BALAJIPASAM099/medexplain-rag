/* Motion primitives. GSAP is the engine; every helper is a no-op when the
   visitor prefers reduced motion or the library is unavailable, so callers
   never need to branch. */

export const gsap = window.gsap || null;
export const ScrollTrigger = window.ScrollTrigger || null;

export const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
export const canAnimate = Boolean(gsap) && !reducedMotion;
export const finePointer = window.matchMedia('(hover: hover) and (pointer: fine)').matches;

if (gsap && ScrollTrigger) gsap.registerPlugin(ScrollTrigger);

/* Shared easing vocabulary, so the product moves with one voice. */
export const EASE = { out: 'power3.out', inOut: 'power2.inOut', spring: 'back.out(1.6)', soft: 'expo.out' };

let lenis = null;
export const setLenis = (instance) => { lenis = instance; };
export const getLenis = () => lenis;

/** Scroll an element into view, through Lenis when it is running. */
export function scrollToElement(element, { offset = -84 } = {}) {
  if (!element) return;
  if (lenis) lenis.scrollTo(element, { offset, duration: 0.9 });
  else element.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'start' });
}

/** Freshly rendered nodes rise in, staggered. */
export function staggerIn(nodes, vars = {}) {
  const list = [...(nodes || [])];
  if (!canAnimate || !list.length) return;
  gsap.fromTo(list,
    { opacity: 0, y: 14 },
    { opacity: 1, y: 0, duration: 0.45, ease: EASE.out, stagger: 0.05, clearProps: 'transform,opacity', ...vars });
}

/** Meters and bars grow from zero with a transform (never width). */
export function growBars(scope, selector = '.meter-fill, .breakdown-bar i, .contribution-bar i, .dist-seg') {
  if (!canAnimate || !scope) return;
  const bars = scope.querySelectorAll(selector);
  if (!bars.length) return;
  gsap.fromTo(bars,
    { scaleX: 0 },
    { scaleX: 1, duration: 0.7, ease: EASE.soft, stagger: 0.03, delay: 0.1, clearProps: 'transform' });
}

/** Count a number up to its final value. */
export function countUp(node, value, { duration = 0.9 } = {}) {
  const target = Number(value);
  if (!canAnimate || !Number.isFinite(target)) { node.textContent = value; return; }
  const state = { n: 0 };
  gsap.to(state, {
    n: target, duration, ease: EASE.out,
    onUpdate: () => { node.textContent = Math.round(state.n); },
    onComplete: () => { node.textContent = value; },
  });
}
