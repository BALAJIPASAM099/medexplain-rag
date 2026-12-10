/* Assessment page: the conversation on the left, the explainability
   inspector on the right. */
import { $, $$, escapeHtml, percent, plural, storage, titleCase, uid } from '../lib/dom.js';
import { api } from '../lib/api.js';
import { toast } from '../lib/toast.js';
import { canAnimate, gsap, EASE, growBars, staggerIn } from '../lib/motion.js';
import {
  LIMITS, bindCharCount, clearFieldError, initProfile, readProfile, shake,
  showServerFieldError, validateAge, validateImage, validateMessage,
} from '../forms.js';
import { triageBanner } from '../components/triage.js';
import { reliefPanel } from '../components/relief.js';
import { candidateCard, citePill, emptyState, evidenceCard, proseHtml } from '../components/results.js';

const el = {
  thread: $('#thread'),
  composer: $('#composer'),
  composerRow: $('.composer-row'),
  message: $('#message'),
  send: $('#send'),
  imageInput: $('#image-input'),
  attachments: $('#attachments'),
  prompts: $('#prompts'),
  capabilities: $('#capabilities'),
  inspector: $('#inspector-body'),
  latency: $('#latency'),
  tabs: $('.tabs'),
  counter: $('#char-count'),
};

const state = { attachments: [], busy: false };

const ASSISTANT_AVATAR = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>';
const USER_AVATAR = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="8" r="3.5"/><path d="M5 20a7 7 0 0114 0"/></svg>';

function scrollThread() {
  requestAnimationFrame(() => { el.thread.scrollTop = el.thread.scrollHeight; });
}

/* --- Capability chips ---------------------------------------------------- */
async function loadHealth() {
  try {
    const data = await api('/api/health');
    const chips = [
      data.gemini.available
        ? { label: `Gemini · ${data.gemini.model || 'ready'}`, cls: 'chip--on' }
        : { label: 'Gemini offline', cls: 'chip--warn' },
      {
        label: `${data.retrieval.engine === 'faiss' ? 'FAISS' : 'Exact'} · ${data.retrieval.documents || 0} docs`,
        cls: data.retrieval.documents ? 'chip--on' : 'chip--off',
      },
      {
        label: data.outcome_model.available ? 'Model' : 'Model untrained',
        cls: data.outcome_model.available ? 'chip--on' : 'chip--off',
      },
    ];
    el.capabilities.innerHTML = chips
      .map((chip) => `<span class="chip ${chip.cls}">${escapeHtml(chip.label)}</span>`).join('');
    staggerIn(el.capabilities.children, { y: -6 });

    if (!data.gemini.available && !storage.session.get('medexplain-offline-notice')) {
      storage.session.set('medexplain-offline-notice', '1');
      toast('Offline mode: add GEMINI_API_KEY to .env for AI analysis and image understanding.', { duration: 5000 });
    }
  } catch {
    el.capabilities.innerHTML = '<span class="chip chip--warn">Server unreachable</span>';
  }
}

/* --- Attachments: picker, drag-and-drop, paste ---------------------------- */
function renderAttachments() {
  el.attachments.hidden = state.attachments.length === 0;
  el.attachments.innerHTML = state.attachments.map((item) => `
    <div class="attachment">
      <img src="${item.url}" alt="Preview of ${escapeHtml(item.file.name)}">
      <button type="button" data-remove="${item.id}" aria-label="Remove ${escapeHtml(item.file.name)}">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>
      </button>
    </div>`).join('');
}

function addFiles(files) {
  for (const file of files) {
    if (state.attachments.length >= LIMITS.images) {
      toast(`Up to ${LIMITS.images} images per message.`, { type: 'error' });
      break;
    }
    const error = validateImage(file);
    if (error) { toast(error, { type: 'error' }); continue; }
    state.attachments.push({ file, url: URL.createObjectURL(file), id: uid() });
  }
  renderAttachments();
}

el.imageInput.addEventListener('change', (event) => {
  addFiles(event.target.files);
  event.target.value = '';
});

el.attachments.addEventListener('click', (event) => {
  const button = event.target.closest('[data-remove]');
  if (!button) return;
  const item = state.attachments.find((entry) => entry.id === button.dataset.remove);
  if (item) URL.revokeObjectURL(item.url);
  state.attachments = state.attachments.filter((entry) => entry.id !== button.dataset.remove);
  renderAttachments();
});

['dragenter', 'dragover'].forEach((type) => el.composer.addEventListener(type, (event) => {
  if (!event.dataTransfer?.types?.includes('Files')) return;
  event.preventDefault();
  el.composerRow.classList.add('is-dragover');
}));
['dragleave', 'drop'].forEach((type) => el.composer.addEventListener(type, (event) => {
  if (type === 'dragleave' && el.composer.contains(event.relatedTarget)) return;
  el.composerRow.classList.remove('is-dragover');
}));
el.composer.addEventListener('drop', (event) => {
  if (!event.dataTransfer?.files?.length) return;
  event.preventDefault();
  addFiles(event.dataTransfer.files);
});
el.message.addEventListener('paste', (event) => {
  const images = [...(event.clipboardData?.files || [])].filter((file) => file.type.startsWith('image/'));
  if (!images.length) return;
  event.preventDefault();
  addFiles(images);
});

/* --- Messages ------------------------------------------------------------ */
function addUserMessage(text, images) {
  const thumbs = images.length
    ? `<div class="msg-images">${images.map((image) => `<img src="${image.url}" alt="Attached image">`).join('')}</div>`
    : '';
  el.thread.insertAdjacentHTML('beforeend', `
    <article class="msg msg--user">
      <div class="msg-avatar" aria-hidden="true">${USER_AVATAR}</div>
      <div class="msg-body"><div class="bubble">${thumbs}${text ? `<p>${escapeHtml(text)}</p>` : ''}</div></div>
    </article>`);
  scrollThread();
}

function addPendingMessage() {
  const id = `pending-${uid()}`;
  el.thread.insertAdjacentHTML('beforeend', `
    <article class="msg msg--assistant" id="${id}">
      <div class="msg-avatar" aria-hidden="true">${ASSISTANT_AVATAR}</div>
      <div class="msg-body">
        <div class="bubble"><div class="typing" role="status" aria-label="Working"><span></span><span></span><span></span></div></div>
        <div class="msg-meta">Analysing symptoms · retrieving evidence · building explanation</div>
      </div>
    </article>`);
  scrollThread();
  return document.getElementById(id);
}

function resolvePending(node, data) {
  const count = data.analysis?.symptoms?.length || 0;
  const reliefCount = data.relief?.options?.length || 0;
  const meta = [
    `${plural(count, 'symptom')} identified`,
    data.generator === 'gemini' ? 'Gemini · grounded' : 'Offline composer · grounded',
    plural(data.evidence?.length || 0, 'source'),
  ];
  if (reliefCount) meta.push(plural(reliefCount, 'relief option'));

  const body = $('.msg-body', node);
  body.innerHTML = `
    ${triageBanner(data.triage)}
    <div class="bubble">${proseHtml(data.response, { citations: true })}</div>
    <div class="msg-meta">${meta.map(escapeHtml).join('<span class="dot"></span>')}</div>`;
  staggerIn(body.children, { stagger: 0.08 });
  scrollThread();
}

function failPending(node, message) {
  $('.msg-body', node).innerHTML = `
    <div class="triage triage--emergency" role="alert">
      <div class="triage-text"><strong>That did not go through</strong><span>${escapeHtml(message)}</span></div>
    </div>
    <div class="msg-meta">Nothing was saved · you can try again</div>`;
}

/* --- Inspector panels ----------------------------------------------------- */
function renderReasoning(data) {
  const { explanation, analysis, image } = data;
  const parts = [];

  if (analysis.symptoms.length || analysis.denied.length) {
    parts.push(`
      <div class="section-label"><span>Extracted from your words</span><span>${escapeHtml(analysis.method)}</span></div>
      <div class="card">
        <div class="tags p-3">
          ${analysis.symptoms.map((s) => `<span class="tag tag--match" title="${escapeHtml(s.quote || s.symptom)}">${escapeHtml(s.symptom)}${s.severity ? ` · ${escapeHtml(s.severity)}` : ''}</span>`).join('')}
          ${analysis.denied.map((s) => `<span class="tag tag--denied">${escapeHtml(s)}</span>`).join('')}
          ${(image?.findings || []).map((f) => `<span class="tag tag--image">${escapeHtml(f)}</span>`).join('')}
        </div>
        ${analysis.duration ? `<div class="note mx-3 mb-3">Duration mentioned: <b>${escapeHtml(analysis.duration)}</b></div>` : ''}
      </div>`);
  }

  if (explanation.candidates?.length) {
    const w = explanation.weights;
    parts.push(`<div class="section-label"><span>Ranked conditions</span><span>${plural(explanation.candidates.length, 'candidate')}</span></div>`);
    parts.push(explanation.candidates.map(candidateCard).join(''));
    parts.push(`<p class="note">Score = ${w.coverage} × coverage + ${w.specificity} × specificity + ${w.evidence} × evidence, minus a penalty for symptoms you ruled out. Capped at 0.92 — a triage aid, never a diagnosis.</p>`);
  } else {
    parts.push(emptyState('No condition could be ranked', explanation.note || 'Try describing your symptoms in more detail.'));
  }

  if (explanation.red_flags?.length) {
    parts.push(`
      <div class="section-label"><span>Warning signs matched</span></div>
      <div class="card p-3">
        <div class="tags p-0">
          ${explanation.red_flags.map((f) => `<span class="tag tag--denied no-underline">${escapeHtml(f.flag)}</span>`).join('')}
        </div>
        <p class="chain-sub mt-2">Sourced from: ${explanation.red_flags.map((f) => escapeHtml(f.source_title)).join(', ')}</p>
      </div>`);
  }
  return parts.join('');
}

function renderMap(data) {
  const chains = data.explanation.symptom_map || [];
  if (!chains.length) {
    return emptyState('No symptoms mapped', 'Once symptoms are recognised, each is traced to the evidence that mentions it and the conditions it points toward.');
  }
  return `
    <div class="section-label"><span>Symptom → Evidence → Condition</span><span>${plural(chains.length, 'chain')}</span></div>
    ${chains.map((chain) => `
      <div class="chain ${chain.unresolved ? 'chain--unresolved' : ''}">
        <div class="chain-rail"></div>
        <div class="chain-step">
          <p class="eyebrow">Symptom${chain.origin === 'image' ? ' · from image' : ''}</p>
          <p class="chain-value">${escapeHtml(titleCase(chain.symptom))}</p>
        </div>
        <div class="chain-step">
          <p class="eyebrow">Supporting evidence</p>
          ${chain.evidence.length
            ? chain.evidence.map((e) => `<p class="chain-sub">${citePill(e.id)} ${escapeHtml(e.title)}</p>`).join('')
            : '<p class="chain-sub">No document in the knowledge base mentions this symptom.</p>'}
        </div>
        <div class="chain-step">
          <p class="eyebrow">Possible condition</p>
          ${chain.conditions.length
            ? `<div class="chain-conditions">${chain.conditions.map((c) => `<span class="tag tag--match">${escapeHtml(c.condition)} · ${c.score.toFixed(2)}</span>`).join('')}</div>`
            : '<p class="chain-sub">Not matched to any ranked condition.</p>'}
        </div>
      </div>`).join('')}`;
}

function renderEvidence(data) {
  const documents = data.evidence || [];
  const imageBlocks = (data.image?.reports || []).map((report) => `
    <div class="image-report">
      <h4>◈ Image analysis${report.filename ? ` · ${escapeHtml(report.filename)}` : ''}</h4>
      <p>${escapeHtml(report.description || report.error || 'No description available.')}</p>
      ${report.findings?.length ? `<div class="tags p-0">${report.findings.map((f) => `<span class="tag tag--image">${escapeHtml(f)}</span>`).join('')}</div>` : ''}
      ${report.concerns?.length ? `<p class="chain-sub">Noted: ${report.concerns.map(escapeHtml).join('; ')}</p>` : ''}
      ${report.limitations ? `<p class="chain-sub"><em>${escapeHtml(report.limitations)}</em></p>` : ''}
    </div>`).join('');

  if (!documents.length) {
    return imageBlocks + emptyState('No evidence retrieved', 'Nothing in the knowledge base was similar enough to what you described to count as support.');
  }

  const meta = data.meta?.retrieval || {};
  return `
    ${imageBlocks}
    <div class="section-label">
      <span>Retrieved documents</span>
      <span>${escapeHtml(meta.engine || '')} · ${escapeHtml(meta.backend_label || '')}</span>
    </div>
    ${documents.map((document) => evidenceCard(document, { anchor: true })).join('')}
    <p class="note">Similarity is cosine similarity in the ${escapeHtml(meta.dimension || '?')}-dimension embedding space. Only documents above the relevance floor were passed to the generator. <a href="/knowledge">Browse the full corpus →</a></p>`;
}

function renderModel(data) {
  const meta = data.meta || {};
  const retrieval = meta.retrieval || {};
  const parts = [`
    <div class="section-label"><span>Pipeline</span><span>${meta.elapsed_ms || 0} ms</span></div>
    <div class="card p-3">
      <dl class="kv">
        <dt>Generator</dt><dd>${escapeHtml(data.generator)}</dd>
        <dt>Symptom extraction</dt><dd>${escapeHtml(data.analysis.method)}</dd>
        <dt>Embedding backend</dt><dd>${escapeHtml(retrieval.backend_label || 'n/a')}</dd>
        <dt>Search engine</dt><dd>${escapeHtml(retrieval.engine || 'n/a')}</dd>
        <dt>Vector dimension</dt><dd>${escapeHtml(retrieval.dimension || 0)}</dd>
        <dt>Corpus size</dt><dd>${escapeHtml(retrieval.documents || 0)}</dd>
        <dt>Citations emitted</dt><dd>${(data.citations || []).length}</dd>
      </dl>
    </div>`];

  if (data.outcome) {
    const o = data.outcome;
    parts.push(`
      <div class="section-label"><span>Outcome estimate</span><span>gradient boosting</span></div>
      <div class="card">
        <div class="stat"><span class="stat-value">${percent(o.probability)}</span><span class="stat-label">${escapeHtml(o.label)}</span></div>
        <div class="px-3 pb-3">
          <div class="meter-track"><div class="meter-fill meter-fill--possible" style="width:${percent(o.probability)}"></div></div>
        </div>
        ${o.contributions?.length ? `
          <div class="px-3 pb-3">
            <div class="section-label"><span>What drove it</span></div>
            ${o.contributions.map((c) => `
              <div class="contribution">
                <span>${escapeHtml(c.feature)}</span>
                <div class="contribution-bar"><i style="width:${percent(Math.min(1, Math.abs(c.impact) * 3))}"></i></div>
                <code>${c.impact >= 0 ? '+' : ''}${c.impact.toFixed(3)}</code>
              </div>`).join('')}
          </div>` : ''}
        <div class="px-3 pb-3">
          <dl class="kv">
            <dt>Test accuracy</dt><dd>${escapeHtml(o.metrics?.accuracy ?? 'n/a')}</dd>
            <dt>ROC AUC</dt><dd>${escapeHtml(o.metrics?.roc_auc ?? 'n/a')}</dd>
            <dt>CV accuracy</dt><dd>${escapeHtml(o.metrics?.cv_accuracy_mean ?? 'n/a')}</dd>
            <dt>Training rows</dt><dd>${escapeHtml(o.metrics?.rows ?? 'n/a')}</dd>
          </dl>
        </div>
      </div>
      <p class="note">${escapeHtml(o.caveat)}</p>`);
  } else {
    parts.push(`
      <div class="section-label"><span>Outcome estimate</span></div>
      <div class="note">Not trained. Run <code>python scripts/train_outcome_model.py</code> to enable this panel.</div>`);
  }

  const gemini = meta.gemini || {};
  parts.push(`
    <div class="section-label"><span>Gemini</span></div>
    <div class="card p-3">
      <dl class="kv">
        <dt>Status</dt><dd>${gemini.available ? 'connected' : 'offline'}</dd>
        <dt>SDK</dt><dd>${escapeHtml(gemini.sdk || 'n/a')}</dd>
        <dt>Model</dt><dd>${escapeHtml(gemini.model || 'n/a')}</dd>
      </dl>
      ${gemini.message ? `<p class="note mt-2">${escapeHtml(gemini.message)}</p>` : ''}
    </div>`);
  return parts.join('');
}

/* --- Tabs ----------------------------------------------------------------- */
const thumb = $('.tab-thumb', el.tabs);

function moveThumb(instant = false) {
  const active = $('.tab.is-active', el.tabs);
  if (!thumb || !active || !gsap) return;
  el.tabs.classList.add('has-thumb');
  gsap.to(thumb, {
    x: active.offsetLeft - thumb.offsetLeft, width: active.offsetWidth,
    duration: instant || !canAnimate ? 0 : 0.36, ease: EASE.out, overwrite: true,
  });
}

function panelFor(name) {
  return $(`.panel[data-panel="${name}"]`, el.inspector);
}

function activatePanel(name, { animate = true } = {}) {
  $$('.tab', el.tabs).forEach((tab) => {
    const active = tab.dataset.panel === name;
    tab.classList.toggle('is-active', active);
    tab.setAttribute('aria-selected', String(active));
    tab.tabIndex = active ? 0 : -1;
  });
  $$('.panel', el.inspector).forEach((panel) => {
    const active = panel.dataset.panel === name;
    panel.classList.toggle('is-active', active);
    panel.hidden = !active;
  });
  moveThumb();
  if (animate) {
    const panel = panelFor(name);
    staggerIn(panel.children, { duration: 0.38, stagger: 0.04 });
    growBars(panel);
  }
  el.inspector.scrollTop = 0;
}

$$('.tab', el.tabs).forEach((tab) => tab.addEventListener('click', () => activatePanel(tab.dataset.panel)));

// Arrow keys move between tabs, as the tablist pattern expects.
el.tabs.addEventListener('keydown', (event) => {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
  const tabs = $$('.tab', el.tabs);
  const index = tabs.indexOf(document.activeElement);
  if (index < 0) return;
  event.preventDefault();
  const next = event.key === 'Home' ? 0
    : event.key === 'End' ? tabs.length - 1
    : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
  tabs[next].focus();
  activatePanel(tabs[next].dataset.panel);
});

function setTabCount(name, count) {
  const tab = $(`.tab[data-panel="${name}"]`, el.tabs);
  if (!tab) return;
  $('.tab-count', tab)?.remove();
  if (count) tab.insertAdjacentHTML('beforeend', `<span class="tab-count">${count}</span>`);
}

function renderInspector(data) {
  const panels = {
    reasoning: renderReasoning(data),
    relief: reliefPanel(data.relief),
    map: renderMap(data),
    evidence: renderEvidence(data),
    model: renderModel(data),
  };
  for (const [name, html] of Object.entries(panels)) panelFor(name).innerHTML = html;

  setTabCount('reasoning', data.explanation?.candidates?.length);
  setTabCount('relief', data.relief?.options?.length);
  setTabCount('evidence', data.evidence?.length);

  el.latency.textContent = `${data.meta?.elapsed_ms || 0} ms`;
  el.latency.hidden = false;
  activatePanel('reasoning');
}

function showInspectorLoading() {
  panelFor('reasoning').innerHTML = `
    <div class="skeleton h-14"></div><div class="skeleton h-36"></div><div class="skeleton h-36"></div>`;
  activatePanel('reasoning', { animate: false });
}

/* Citation pills jump to the Evidence tab and flash the document. */
document.addEventListener('click', (event) => {
  const cite = event.target.closest('[data-cite]');
  if (!cite) return;
  activatePanel('evidence');
  const card = document.getElementById(`doc-${cite.dataset.cite}`);
  if (!card) {
    toast(`${cite.dataset.cite} was cited but is not among the retrieved documents.`);
    return;
  }
  card.scrollIntoView({ block: 'center', behavior: 'smooth' });
  card.classList.remove('card--flash');
  void card.offsetWidth;
  card.classList.add('card--flash');
});

document.addEventListener('keydown', (event) => {
  if (event.key !== 'Enter' && event.key !== ' ') return;
  const cite = event.target.closest?.('[data-cite]');
  if (cite) { event.preventDefault(); cite.click(); }
});

/* --- Submission ----------------------------------------------------------- */
function setBusy(busy) {
  state.busy = busy;
  el.send.disabled = busy;
  el.message.disabled = busy;
  el.composer.setAttribute('aria-busy', String(busy));
}

async function submit(text) {
  const images = [...state.attachments];
  const profile = readProfile();
  addUserMessage(text, images);

  el.message.value = '';
  el.message.style.height = 'auto';
  el.message.dispatchEvent(new Event('input'));
  state.attachments = [];
  renderAttachments();
  el.prompts.hidden = true;

  const pending = addPendingMessage();
  const previousReasoning = panelFor('reasoning').innerHTML;
  showInspectorLoading();
  setBusy(true);

  try {
    let request;
    if (images.length) {
      const form = new FormData();
      form.append('message', text);
      for (const [key, value] of Object.entries(profile)) {
        form.append(key, value === true ? '1' : (value || ''));
      }
      images.forEach((item) => form.append('images', item.file, item.file.name));
      request = { method: 'POST', form };
    } else {
      request = { method: 'POST', json: { message: text, profile, source: 'chat' } };
    }

    const data = await api('/api/chat', request);
    resolvePending(pending, data);
    renderInspector(data);
  } catch (error) {
    failPending(pending, error.message);
    panelFor('reasoning').innerHTML = previousReasoning;
    showServerFieldError(error);
    toast(error.message, { type: 'error' });
    el.message.value = text; // do not make them retype it
    el.message.dispatchEvent(new Event('input'));
  } finally {
    setBusy(false);
    images.forEach((item) => URL.revokeObjectURL(item.url));
    el.message.focus();
  }
}

el.composer.addEventListener('submit', (event) => {
  event.preventDefault();
  if (state.busy) return;

  const text = el.message.value.trim();
  const problem = (!text && !state.attachments.length)
    ? 'Describe what you are feeling, or attach an image.'
    : validateMessage(text) || validateAge($('#age')?.value);

  if (problem) {
    shake(el.composerRow);
    toast(problem, { type: 'error' });
    if (validateAge($('#age')?.value)) $('#profile')?.setAttribute('open', '');
    else el.message.focus();
    return;
  }
  clearFieldError($('#age'));
  submit(text);
});

el.message.addEventListener('keydown', (event) => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    el.composer.requestSubmit();
  }
});

el.message.addEventListener('input', () => {
  el.message.style.height = 'auto';
  el.message.style.height = `${Math.min(el.message.scrollHeight, 160)}px`;
});

el.prompts.addEventListener('click', (event) => {
  const button = event.target.closest('button');
  if (!button) return;
  el.message.value = button.textContent.trim();
  el.message.focus();
  el.message.dispatchEvent(new Event('input'));
});

/* --- Boot ----------------------------------------------------------------- */
initProfile();
bindCharCount(el.message, el.counter, LIMITS.message);
activatePanel('reasoning', { animate: false });
moveThumb(true);
window.addEventListener('resize', () => moveThumb(true));
document.fonts?.ready.then(() => moveThumb(true));
loadHealth();
if (window.matchMedia('(min-width: 961px)').matches) el.message.focus();
