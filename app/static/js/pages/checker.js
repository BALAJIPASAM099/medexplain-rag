/* Structured symptom checker. Builds a natural-language sentence from the
   ticked boxes and sends it through the same /api/chat pipeline as the chat,
   so there is one code path and the reasoning is identical. */
import { $, $$, escapeHtml, plural } from '../lib/dom.js';
import { api } from '../lib/api.js';
import { toast } from '../lib/toast.js';
import { growBars, scrollToElement, staggerIn } from '../lib/motion.js';
import {
  clearFieldError, initProfile, readProfile, setFieldError, setLoading, shake,
  showServerFieldError, validateAge,
} from '../forms.js';
import { triageBanner } from '../components/triage.js';
import { reliefPanel } from '../components/relief.js';
import { candidateCard, emptyState, errorState, evidenceCard, proseHtml } from '../components/results.js';

const form = $('#checker-form');
const resultBox = $('#checker-result');
const submitButton = $('#checker-submit');
const countLabel = $('#selected-count');
const filterInput = $('#symptom-filter');
const clearButton = $('#clear-symptoms');

// A symptom can sit under more than one body system; count it once.
const selectedSymptoms = () => [...new Set($$('input[name="symptom"]:checked', form).map((input) => input.value))];

function updateCount() {
  const count = selectedSymptoms().length;
  countLabel.textContent = count ? `${plural(count, 'symptom')} selected` : 'No symptoms selected';
  submitButton.disabled = count === 0;
  clearButton.hidden = count === 0;
}

/* Compose a sentence the extractor can parse, rather than posting raw tags. */
function composeMessage() {
  const symptoms = selectedSymptoms();
  const severity = $('#severity').value;
  const duration = $('#duration').value;
  const notes = $('#notes').value.trim();

  const listed = symptoms.length > 1
    ? `${symptoms.slice(0, -1).join(', ')} and ${symptoms.at(-1)}`
    : symptoms[0] || '';

  let message = `I have ${severity ? `${severity} ` : ''}${listed}`;
  if (duration) message += ` ${duration}`;
  message += '.';
  if (notes) message += ` ${notes}`;
  return message;
}

/* Filter: narrows the tick-box list as you type. */
filterInput?.addEventListener('input', () => {
  const term = filterInput.value.trim().toLowerCase();
  let visible = 0;
  $$('.symptom-group', form).forEach((group) => {
    let groupVisible = 0;
    $$('.checkbox', group).forEach((label) => {
      const match = !term || label.textContent.toLowerCase().includes(term);
      label.hidden = !match;
      if (match) groupVisible += 1;
    });
    group.hidden = groupVisible === 0;
    visible += groupVisible;
  });
  $('#symptom-filter-empty').hidden = visible > 0;
});

clearButton.addEventListener('click', () => {
  $$('input[name="symptom"]:checked', form).forEach((input) => { input.checked = false; });
  updateCount();
});

form.addEventListener('change', updateCount);

form.addEventListener('submit', async (event) => {
  event.preventDefault();

  if (!selectedSymptoms().length) {
    shake($('.checker-actions'));
    toast('Select at least one symptom.', { type: 'error' });
    return;
  }
  const age = $('#age');
  const ageError = validateAge(age.value);
  if (ageError) {
    setFieldError(age, ageError);
    age.focus();
    return;
  }
  clearFieldError(age);

  const message = composeMessage();
  setLoading(submitButton, true);
  resultBox.innerHTML = '<div class="skeleton h-24 mb-3"></div><div class="skeleton h-40"></div>';
  scrollToElement(resultBox);

  try {
    const data = await api('/api/chat', {
      method: 'POST',
      json: { message, profile: readProfile(), source: 'checker' },
    });
    renderResult(data, message);
  } catch (error) {
    resultBox.innerHTML = errorState(error.message);
    if (!showServerFieldError(error)) toast(error.message, { type: 'error' });
  } finally {
    setLoading(submitButton, false);
    updateCount();
  }
});

function renderResult(data, message) {
  const candidates = (data.explanation?.candidates || []).map(candidateCard).join('');
  const evidence = (data.evidence || []).map((document) => evidenceCard(document)).join('');

  resultBox.innerHTML = `
    <section class="checker-result" aria-live="polite">
      <header class="page-head page-head--stacked">
        <div>
          <p class="eyebrow">Assessment</p>
          <h2>What this suggests</h2>
          <p class="detail-note">Interpreted as: “${escapeHtml(message)}”</p>
        </div>
      </header>

      ${triageBanner(data.triage)}

      <div class="card p-4 report-prose">${proseHtml(data.response)}</div>

      <div class="result-columns">
        <div>
          <div class="section-label"><span>Ranked conditions</span></div>
          ${candidates || emptyState('Nothing ranked', 'Try selecting more symptoms.')}
        </div>
        <div>${reliefPanel(data.relief)}</div>
      </div>

      <div class="section-label"><span>Supporting evidence</span></div>
      ${evidence || emptyState('No evidence retrieved', 'Nothing in the knowledge base was similar enough to count as support.')}

      <p class="note">
        ${data.record_id ? `Saved to your <a href="/history">history</a> · <a href="/history/${encodeURIComponent(data.record_id)}/report">open the printable report</a>. ` : ''}
        ${escapeHtml(data.meta?.disclaimer || '')}
      </p>
    </section>`;

  const section = resultBox.firstElementChild;
  staggerIn(section.children, { stagger: 0.07 });
  growBars(section);
  scrollToElement(resultBox);
}

initProfile();
updateCount();
