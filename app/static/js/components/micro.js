/* Pointer micro-interactions, in the spirit of React Bits / Framer Motion
   components but written for plain DOM + GSAP. All are pointer-fine only
   and disabled under reduced motion.

     data-spotlight    a soft light follows the pointer across the surface
     data-magnetic     the element leans toward the pointer and springs back
     data-tilt         the card tilts a few degrees in 3D toward the pointer
*/
import { canAnimate, finePointer, gsap } from '../lib/motion.js';

function initSpotlight() {
  // CSS does the drawing; this only feeds it the pointer position.
  document.addEventListener('pointermove', (event) => {
    const card = event.target.closest?.('[data-spotlight]');
    if (!card) return;
    const box = card.getBoundingClientRect();
    card.style.setProperty('--mx', `${event.clientX - box.left}px`);
    card.style.setProperty('--my', `${event.clientY - box.top}px`);
  }, { passive: true });
}

function initMagnetic() {
  document.querySelectorAll('[data-magnetic]').forEach((node) => {
    const strength = Number(node.dataset.magnetic) || 0.28;
    const moveX = gsap.quickTo(node, 'x', { duration: 0.4, ease: 'power3.out' });
    const moveY = gsap.quickTo(node, 'y', { duration: 0.4, ease: 'power3.out' });

    node.addEventListener('pointermove', (event) => {
      const box = node.getBoundingClientRect();
      moveX((event.clientX - (box.left + box.width / 2)) * strength);
      moveY((event.clientY - (box.top + box.height / 2)) * strength);
    });
    node.addEventListener('pointerleave', () => {
      gsap.to(node, { x: 0, y: 0, duration: 0.7, ease: 'elastic.out(1, 0.45)', overwrite: true });
    });
  });
}

function initTilt() {
  document.querySelectorAll('[data-tilt]').forEach((node) => {
    const max = Number(node.dataset.tilt) || 5;
    gsap.set(node, { transformPerspective: 900 });
    const rotateX = gsap.quickTo(node, 'rotationX', { duration: 0.5, ease: 'power3.out' });
    const rotateY = gsap.quickTo(node, 'rotationY', { duration: 0.5, ease: 'power3.out' });

    node.addEventListener('pointermove', (event) => {
      const box = node.getBoundingClientRect();
      const px = (event.clientX - box.left) / box.width - 0.5;
      const py = (event.clientY - box.top) / box.height - 0.5;
      rotateY(px * max * 2);
      rotateX(-py * max * 2);
    });
    node.addEventListener('pointerleave', () => { rotateX(0); rotateY(0); });
  });
}

export function initMicroInteractions() {
  if (!finePointer) return;
  initSpotlight();
  if (!canAnimate) return;
  initMagnetic();
  initTilt();
}
