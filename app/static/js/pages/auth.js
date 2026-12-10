/* Sign-in and register pages: instant field validation, a password strength
   meter, show/hide password, and a loading state on submit. The server
   validates everything again; this is for fast, specific feedback. */
import { $, $$ } from '../lib/dom.js';
import { clearFieldError, setFieldError, setLoading, shake } from '../forms.js';

const form = $('#auth-form');
const submit = $('#auth-submit');
const password = $('#password');
const confirm = $('#confirm');
const strength = $('#strength');
const isRegister = Boolean(confirm);
const minPassword = Number(password?.getAttribute('minlength')) || 8;

const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/;

const RULES = {
  name: (value) => (!value.trim() ? 'Enter your name.' : null),
  email: (value) => {
    if (!value.trim()) return 'Enter your email address.';
    return EMAIL.test(value.trim()) ? null : 'Enter a valid email address, like name@example.com.';
  },
  password: (value) => {
    if (!value) return 'Enter your password.';
    if (!isRegister) return null;
    if (value.length < minPassword) return `Use at least ${minPassword} characters.`;
    if (/^\d+$/.test(value) || /^[a-zA-Z]+$/.test(value)) return 'Mix letters with at least one number or symbol.';
    return null;
  },
  confirm: (value) => (value !== password.value ? 'The two passwords do not match.' : null),
};

function validate(input) {
  const rule = RULES[input.name];
  if (!rule) return true;
  const error = rule(input.value);
  if (error) setFieldError(input, error); else clearFieldError(input);
  return !error;
}

const inputs = $$('input:not([type="hidden"])', form);

inputs.forEach((input) => {
  // Validate when they leave a field; once it is flagged, re-check as they type.
  input.addEventListener('blur', () => { if (input.value) validate(input); });
  input.addEventListener('input', () => {
    if (input.getAttribute('aria-invalid') === 'true') validate(input);
    if (input === password && confirm?.value) validate(confirm);
  });
});

/* 0-4: length, mixed case, digit, symbol. A guide, not a guarantee. */
function score(value) {
  if (!value) return 0;
  let points = 0;
  if (value.length >= minPassword) points += 1;
  if (value.length >= 12 || (/[a-z]/.test(value) && /[A-Z]/.test(value))) points += 1;
  if (/\d/.test(value)) points += 1;
  if (/[^a-zA-Z0-9]/.test(value)) points += 1;
  return points;
}

if (strength) {
  password.addEventListener('input', () => { strength.dataset.score = String(score(password.value)); });
}

$$('[data-toggle-password]').forEach((button) => {
  button.addEventListener('click', () => {
    const input = document.getElementById(button.dataset.togglePassword);
    const reveal = input.type === 'password';
    input.type = reveal ? 'text' : 'password';
    button.textContent = reveal ? 'Hide' : 'Show';
    button.setAttribute('aria-pressed', String(reveal));
    input.focus();
  });
});

form.addEventListener('submit', (event) => {
  const invalid = inputs.filter((input) => !validate(input));
  if (invalid.length) {
    event.preventDefault();
    shake(form);
    invalid[0].focus();
    return;
  }
  setLoading(submit, true);
});

// Returning via the back button should not leave the button spinning.
window.addEventListener('pageshow', () => setLoading(submit, false));
