/* Navigation: theme toggle, scroll state, sliding link indicator, mobile menu,
   and page-to-page transitions. */
import { $, $$, storage } from './lib/dom.js';
import { canAnimate, finePointer, gsap, EASE, getLenis } from './lib/motion.js';

function initTheme() {
  $('#theme-toggle')?.addEventListener('click', () => {
    const root = document.documentElement;
    const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
    root.dataset.theme = next;
    storage.set('medexplain-theme', next);
  });
}

/* The bar frosts and gains a shadow once the page has moved. */
function initScrollState() {
  const topbar = $('.topbar');
  if (!topbar) return;
  const update = () => topbar.classList.toggle('is-scrolled', window.scrollY > 8);
  update();
  window.addEventListener('scroll', update, { passive: true });
}

/* One pill glides between links: it rests on the active page and follows the
   pointer, the way a shared-layout element would. */
function initIndicator() {
  const nav = $('.nav');
  const indicator = $('.nav-indicator');
  if (!nav || !indicator || !canAnimate || !finePointer) return;

  const active = $('.nav-link.is-active', nav);
  nav.classList.add('has-indicator');

  const place = (link, { instant = false, hover = false } = {}) => {
    if (!link) { gsap.to(indicator, { opacity: 0, duration: 0.2 }); return; }
    indicator.classList.toggle('is-hover', hover && link !== active);
    gsap.to(indicator, {
      x: link.offsetLeft, width: link.offsetWidth, opacity: 1,
      duration: instant ? 0 : 0.38, ease: EASE.out, overwrite: true,
    });
  };

  place(active, { instant: true });
  $$('.nav-link', nav).forEach((link) => {
    link.addEventListener('pointerenter', () => place(link, { hover: true }));
    link.addEventListener('focus', () => place(link, { hover: true }));
  });
  nav.addEventListener('pointerleave', () => place(active));
  nav.addEventListener('focusout', (event) => { if (!nav.contains(event.relatedTarget)) place(active); });
  window.addEventListener('resize', () => place(active, { instant: true }));
}

function initMobileMenu() {
  const toggle = $('#nav-toggle');
  const nav = $('.nav');
  const topbar = $('.topbar');
  if (!toggle || !nav) return;

  const isOpen = () => nav.classList.contains('is-open');

  const open = () => {
    nav.classList.add('is-open');
    topbar?.classList.add('is-menu-open');
    toggle.setAttribute('aria-expanded', 'true');
    if (!canAnimate) return;
    gsap.fromTo(nav, { opacity: 0, y: -10 }, { opacity: 1, y: 0, duration: 0.28, ease: EASE.out });
    gsap.fromTo($$('.nav-link', nav),
      { opacity: 0, x: -12 },
      { opacity: 1, x: 0, duration: 0.3, ease: EASE.out, stagger: 0.035, delay: 0.04 });
  };

  const close = ({ focus = false } = {}) => {
    if (!isOpen()) return;
    toggle.setAttribute('aria-expanded', 'false');
    const finish = () => {
      nav.classList.remove('is-open');
      topbar?.classList.remove('is-menu-open');
      if (canAnimate) gsap.set([nav, ...$$('.nav-link', nav)], { clearProps: 'all' });
    };
    if (canAnimate) gsap.to(nav, { opacity: 0, y: -8, duration: 0.18, ease: 'power1.in', onComplete: finish });
    else finish();
    if (focus) toggle.focus();
  };

  toggle.addEventListener('click', () => (isOpen() ? close() : open()));
  document.addEventListener('click', (event) => {
    if (isOpen() && !event.target.closest('.nav') && !event.target.closest('#nav-toggle')) close();
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && isOpen()) close({ focus: true });
  });
  window.matchMedia('(min-width: 901px)').addEventListener('change', (event) => {
    if (event.matches) close();
  });
}

/* Current page eases out before the next one loads. Kept short (~140ms) so
   navigation never feels slower than a plain link. */
function initPageTransitions() {
  if (!canAnimate) return;
  const main = $('main');
  if (!main) return;

  document.addEventListener('click', (event) => {
    const link = event.target.closest('a[href]');
    if (!link || event.defaultPrevented) return;
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (link.target && link.target !== '_self') return;
    if (link.hasAttribute('download') || link.dataset.noTransition !== undefined) return;

    const url = new URL(link.href, window.location.href);
    if (url.origin !== window.location.origin) return;
    if (url.pathname === window.location.pathname && url.search === window.location.search) return;

    event.preventDefault();
    getLenis()?.stop();
    gsap.to(main, {
      opacity: 0, y: -10, duration: 0.14, ease: 'power1.in',
      onComplete: () => { window.location.href = url.href; },
    });
  });

  // Restored from the back/forward cache: undo the exit state.
  window.addEventListener('pageshow', (event) => {
    if (!event.persisted) return;
    gsap.set(main, { clearProps: 'opacity,transform' });
    getLenis()?.start();
  });
}

export function initNavigation() {
  initTheme();
  initScrollState();
  initIndicator();
  initMobileMenu();
  initPageTransitions();
}
