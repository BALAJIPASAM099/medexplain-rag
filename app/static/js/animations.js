/* Page-level motion: Lenis smooth scroll, the entrance sequence, and
   ScrollTrigger reveals. Markup opts in with data attributes:

     data-enter              part of the page-load sequence (in DOM order)
     data-reveal             fades up when scrolled into view
     data-reveal="group"     its children fade up, staggered
     data-count="28"         counts up to the number when visible
     data-parallax="0.12"    drifts against the scroll (scrubbed)
     data-progress           scaleX tracks page scroll (reading progress)
     data-scrub-fill         scaleY tracks its section's scroll (timeline rail)
*/
import { $, $$, storage } from './lib/dom.js';
import { canAnimate, gsap, ScrollTrigger, EASE, reducedMotion, setLenis, countUp } from './lib/motion.js';

/* Lenis drives scroll position; GSAP's ticker drives Lenis, so ScrollTrigger
   and the smoothing share one clock and never drift apart. */
function initSmoothScroll() {
  if (reducedMotion || !window.Lenis || !gsap) return;
  // The assessment workspace scrolls inside its own panes, not the document.
  if (document.body.dataset.layout === 'fixed') return;

  const lenis = new window.Lenis({
    lerp: 0.12,            // responsive, not floaty
    wheelMultiplier: 1,
    smoothWheel: true,
    syncTouch: false,      // native momentum on touch devices
    anchors: { offset: -76 },
    autoRaf: false,
  });
  setLenis(lenis);

  if (ScrollTrigger) lenis.on('scroll', ScrollTrigger.update);
  gsap.ticker.add((time) => lenis.raf(time * 1000));
  gsap.ticker.lagSmoothing(0);
}

function initEntrance() {
  if (!canAnimate) return;
  const timeline = gsap.timeline({ defaults: { ease: EASE.out } });

  // The bar is persistent chrome: it animates in once per visit, not per page.
  const topbar = $('.topbar');
  if (topbar && !storage.session.get('medexplain-seen')) {
    storage.session.set('medexplain-seen', '1');
    timeline.from(topbar, { yPercent: -100, opacity: 0, duration: 0.5, clearProps: 'transform,opacity' }, 0);
  }

  const split = $$('[data-split]');
  split.forEach((heading) => {
    const words = splitWords(heading);
    timeline.from(words, { yPercent: 110, duration: 0.7, ease: EASE.soft, stagger: 0.045 }, 0.08);
  });

  const entering = $$('[data-enter]');
  if (entering.length) {
    timeline.fromTo(entering,
      { opacity: 0, y: 18 },
      { opacity: 1, y: 0, duration: 0.55, stagger: 0.06, clearProps: 'transform' },
      split.length ? 0.22 : 0.05);
  }
}

/* Wrap each word so it can rise out of a clipped line. Screen readers get the
   original sentence through aria-label. */
function splitWords(heading) {
  const text = heading.textContent.trim().replace(/\s+/g, ' ');
  heading.setAttribute('aria-label', text);

  const wrap = (node) => {
    [...node.childNodes].forEach((child) => {
      if (child.nodeType === Node.TEXT_NODE) {
        const fragment = document.createDocumentFragment();
        child.textContent.split(/(\s+)/).forEach((part) => {
          if (!part) return;
          if (/^\s+$/.test(part)) { fragment.append(' '); return; }
          const outer = document.createElement('span');
          outer.className = 'split-word';
          outer.setAttribute('aria-hidden', 'true');
          const inner = document.createElement('span');
          inner.textContent = part;
          // Gradient text is clipped to the element box, so each word carries the class.
          if (node !== heading && node.className) inner.className = node.className;
          outer.append(inner);
          fragment.append(outer);
        });
        child.replaceWith(fragment);
      } else if (child.nodeType === Node.ELEMENT_NODE && child.tagName !== 'BR') {
        wrap(child);
        child.removeAttribute('class');
      }
    });
  };
  wrap(heading);
  heading.style.visibility = 'visible';
  return $$('.split-word > span', heading);
}

function initScrollReveals() {
  if (!canAnimate || !ScrollTrigger) return;

  const singles = $$('[data-reveal]:not([data-reveal="group"])');
  if (singles.length) {
    gsap.set(singles, { y: 24 });
    ScrollTrigger.batch(singles, {
      start: 'top 90%',
      once: true,
      onEnter: (batch) => gsap.to(batch, {
        opacity: 1, y: 0, duration: 0.65, ease: EASE.out, stagger: 0.08, clearProps: 'transform',
      }),
    });
  }

  $$('[data-reveal="group"]').forEach((group) => {
    const children = [...group.children];
    if (!children.length) return;
    gsap.set(children, { y: 24 });
    ScrollTrigger.create({
      trigger: group,
      start: 'top 88%',
      once: true,
      onEnter: () => gsap.to(children, {
        opacity: 1, y: 0, duration: 0.6, ease: EASE.out,
        stagger: { each: 0.07, from: 'start' }, clearProps: 'transform',
      }),
    });
  });

  $$('[data-parallax]').forEach((node) => {
    const strength = Number(node.dataset.parallax) || 0.1;
    gsap.to(node, {
      yPercent: -100 * strength, ease: 'none',
      scrollTrigger: { trigger: node, start: 'top bottom', end: 'bottom top', scrub: 0.4 },
    });
  });

  $$('[data-scrub-fill]').forEach((node) => {
    gsap.to(node, {
      scaleY: 1, ease: 'none',
      scrollTrigger: { trigger: node.parentElement, start: 'top 72%', end: 'bottom 62%', scrub: 0.5 },
    });
  });

  const progress = $('[data-progress]');
  if (progress) {
    gsap.to(progress, {
      scaleX: 1, ease: 'none',
      scrollTrigger: { trigger: document.documentElement, start: 'top top', end: 'bottom bottom', scrub: 0.2 },
    });
  }
}

function initCounters() {
  const counters = $$('[data-count]');
  if (!counters.length) return;
  if (!canAnimate || !ScrollTrigger) return; // server already rendered the final value

  counters.forEach((node) => {
    const value = node.dataset.count;
    node.textContent = '0';
    ScrollTrigger.create({
      trigger: node, start: 'top 92%', once: true,
      onEnter: () => countUp(node, value, { duration: 1.1 }),
    });
  });
}

export function initAnimations() {
  initSmoothScroll();
  initEntrance();
  initScrollReveals();
  initCounters();
  // Fonts and images shift layout after first paint; re-measure triggers.
  if (ScrollTrigger) window.addEventListener('load', () => ScrollTrigger.refresh());
}
