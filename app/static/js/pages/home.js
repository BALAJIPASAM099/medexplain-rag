/* Landing page: the animated product preview. */
import { $, $$ } from '../lib/dom.js';
import { canAnimate, gsap, ScrollTrigger, EASE } from '../lib/motion.js';

/* The preview plays the brief's own example: a symptom is linked to its
   evidence, which is linked to a possible condition. */
function initPreview() {
  const preview = $('#preview');
  if (!preview || !canAnimate) return;

  const nodes = $$('.flow-node', preview);
  const links = $$('.flow-link i', preview);
  const meter = $('.meter-fill', preview);

  gsap.set(nodes, { opacity: 0, y: 12, scale: 0.96 });
  const timeline = gsap.timeline({ delay: 0.75, defaults: { ease: EASE.out } });
  nodes.forEach((node, index) => {
    timeline.to(node, { opacity: 1, y: 0, scale: 1, duration: 0.45, ease: EASE.spring });
    if (links[index]) timeline.to(links[index], { scaleX: 1, duration: 0.4 }, '-=0.12');
  });
  if (meter) timeline.fromTo(meter, { scaleX: 0 }, { scaleX: 1, duration: 0.8, ease: EASE.soft }, '-=0.2');

  // A gentle float once it has settled, and a slow drift against the scroll.
  if (ScrollTrigger) {
    gsap.to(preview, {
      yPercent: -8, ease: 'none',
      scrollTrigger: { trigger: '.hero', start: 'top top', end: 'bottom top', scrub: 0.5 },
    });
  }
}

initPreview();
