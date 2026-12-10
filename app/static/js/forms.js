/* Form behaviour shared by the assessment and checker pages: the remembered
   "about you" profile, client-side validation, and button states. The server
   re-validates everything; this layer exists for fast, specific feedback. */
import { $, storage } from './lib/dom.js';

export const PROFILE_FIELDS = ['age', 'gender', 'blood_pressure', 'cholesterol', 'conditions', 'allergies'];
const PROFILE_KEY = 'medexplain-profile';

const limits = document.body.dataset;
export const LIMITS = {
  message: Number(limits.maxMessage) || 2000,
  note: Number(limits.maxNote) || 500,
  images: Number(limits.maxImages) || 4,
  uploadBytes: (Number(limits.maxUploadMb) || 8) * 1024 * 1024,
};
export const IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/webp'];

/* --- Profile ------------------------------------------------------------ */
export function readProfile() {
  const profile = {};
  for (const field of PROFILE_FIELDS) {
    const node = document.getElementById(field);
    if (node) profile[field] = node.value.trim();
  }
  const pregnant = document.getElementById('pregnant');
  if (pregnant) profile.pregnant = pregnant.checked;
  return profile;
}

/* The same person uses the chat and the checker; remember what they entered
   so they only fill it in once. Stays on this device. */
export function initProfile() {
  const saved = storage.json(PROFILE_KEY);
  for (const [key, value] of Object.entries(saved || {})) {
    const node = document.getElementById(key);
    if (!node || value === undefined || value === null || value === '') continue;
    if (node.type === 'checkbox') node.checked = Boolean(value);
    else node.value = value;
  }

  for (const field of [...PROFILE_FIELDS, 'pregnant']) {
    document.getElementById(field)?.addEventListener('change', () => {
      storage.set(PROFILE_KEY, JSON.stringify(readProfile()));
    });
  }

  const age = document.getElementById('age');
  age?.addEventListener('input', () => {
    const error = validateAge(age.value);
    if (error) setFieldError(age, error); else clearFieldError(age);
  });
}

/* --- Validation --------------------------------------------------------- */
export function validateAge(value) {
  if (value === '' || value === null || value === undefined) return null;
  const age = Number(value);
  if (!Number.isFinite(age) || !Number.isInteger(age)) return 'Enter age as a whole number.';
  if (age < 0 || age > 120) return 'Age must be between 0 and 120.';
  return null;
}

export function validateMessage(text) {
  if (text.length > LIMITS.message) {
    return `That is ${text.length - LIMITS.message} characters over the ${LIMITS.message} limit.`;
  }
  return null;
}

/** Returns an error string for a file that cannot be attached, else null. */
export function validateImage(file) {
  if (!IMAGE_TYPES.includes(file.type)) return `“${file.name}” is not a PNG, JPEG or WebP image.`;
  if (file.size === 0) return `“${file.name}” is empty.`;
  if (file.size > LIMITS.uploadBytes) {
    return `“${file.name}” is larger than the ${Math.round(LIMITS.uploadBytes / 1048576)} MB limit.`;
  }
  return null;
}

/* --- Field feedback ----------------------------------------------------- */
function errorNode(input) {
  const id = `${input.id}-error`;
  let node = document.getElementById(id);
  if (!node) {
    node = document.createElement('p');
    node.id = id;
    node.className = 'field-error';
    node.setAttribute('role', 'alert');
    (input.closest('label, .field') || input).insertAdjacentElement(
      input.closest('label, .field') ? 'beforeend' : 'afterend', node);
  }
  return node;
}

export function setFieldError(input, message) {
  if (!input) return;
  input.setAttribute('aria-invalid', 'true');
  const node = errorNode(input);
  node.textContent = message;
  input.setAttribute('aria-describedby', node.id);
}

export function clearFieldError(input) {
  if (!input) return;
  input.removeAttribute('aria-invalid');
  input.removeAttribute('aria-describedby');
  document.getElementById(`${input.id}-error`)?.remove();
}

/** Point at the field the server rejected, if it is on this page. */
export function showServerFieldError(error) {
  const input = error?.field && document.getElementById(error.field);
  if (!input) return false;
  setFieldError(input, error.message);
  input.closest('details')?.setAttribute('open', '');
  input.focus();
  return true;
}

export function shake(node) {
  if (!node) return;
  node.classList.remove('is-shaking');
  void node.offsetWidth; // restart the animation
  node.classList.add('is-shaking');
}

/* --- Button states ------------------------------------------------------ */
export function setLoading(button, loading) {
  if (!button) return;
  button.classList.toggle('is-loading', loading);
  button.disabled = loading;
  button.setAttribute('aria-busy', String(loading));
}

export function flashSuccess(button, label, restore, delay = 1600) {
  if (!button) return;
  button.classList.add('is-success');
  button.textContent = label;
  setTimeout(() => {
    button.classList.remove('is-success');
    button.textContent = restore;
  }, delay);
}

/** Live "123 / 2000" counter under a textarea. */
export function bindCharCount(textarea, counter, limit) {
  if (!textarea || !counter) return;
  const update = () => {
    const length = textarea.value.length;
    counter.textContent = `${length} / ${limit}`;
    counter.classList.toggle('is-over', length > limit);
  };
  textarea.addEventListener('input', update);
  update();
}

