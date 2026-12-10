/* Runs in <head>, before first paint: applies the saved theme and decides
   whether this visitor gets motion, so nothing flashes or jumps. */
(function () {
  var root = document.documentElement;
  var stored = null;
  try { stored = localStorage.getItem('medexplain-theme'); } catch (e) { /* private mode */ }
  var dark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  root.dataset.theme = stored || (dark ? 'dark' : 'light');

  if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    root.classList.add('motion-ok');
    // If the motion scripts never start, do not leave content hidden.
    setTimeout(function () {
      if (!window.__motionReady) root.classList.remove('motion-ok');
    }, 2500);
  }
})();
