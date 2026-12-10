/* Runs on every page. Page-specific modules are loaded by their templates. */
import { canAnimate } from './lib/motion.js';
import { initNavigation } from './navigation.js';
import { initAnimations } from './animations.js';
import { initMicroInteractions } from './components/micro.js';

// Tell the <head> guard that motion is under control; if it is not going to
// run at all, reveal everything that was waiting on it.
window.__motionReady = true;
if (!canAnimate) document.documentElement.classList.remove('motion-ok');

initNavigation();
initAnimations();
initMicroInteractions();

document.addEventListener('click', (event) => {
  if (event.target.closest('[data-print]')) window.print();
});
