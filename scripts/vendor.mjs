// Copies the browser builds of the motion libraries out of node_modules into
// app/static/vendor, so the Flask app serves them itself (no CDN, works offline).
import { copyFileSync, mkdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = join(dirname(fileURLToPath(import.meta.url)), '..');
const out = join(root, 'app', 'static', 'vendor');
mkdirSync(out, { recursive: true });

const files = {
  'gsap/dist/gsap.min.js': 'gsap.min.js',
  'gsap/dist/ScrollTrigger.min.js': 'ScrollTrigger.min.js',
  'lenis/dist/lenis.min.js': 'lenis.min.js',
};

for (const [from, to] of Object.entries(files)) {
  copyFileSync(join(root, 'node_modules', from), join(out, to));
  console.log(`vendored ${to}`);
}
