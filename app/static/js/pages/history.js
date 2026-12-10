/* History page: insights, the searchable list, and a detail modal with a
   personal note. Scoped server-side to this browser's session cookie. */
import { $, debounce, escapeHtml, formatDate, percent, plural } from '../lib/dom.js';
import { api } from '../lib/api.js';
import { toast } from '../lib/toast.js';
import { canAnimate, countUp, gsap, EASE, growBars, staggerIn } from '../lib/motion.js';
import { LIMITS, bindCharCount, flashSuccess, setLoading } from '../forms.js';
import { createModal } from '../components/modal.js';
import { triageBanner } from '../components/triage.js';
import { reliefPanel } from '../components/relief.js';
import { candidateCard, errorState, evidenceCard, proseHtml } from '../components/results.js';

const listBox = $('#history-list');
const insights = $('#insights');
const searchInput = $('#history-search');
const levelSelect = $('#history-level');
const clearButton = $('#clear-history');
const modalBody = $('#modal-body');
const modalTitle = $('#modal-title');
const modalFoot = $('#modal-foot');
const modal = createModal($('#detail-modal'));

const LEVEL_LABELS = { emergency: 'Emergency', urgent: 'Urgent', routine: 'Routine', 'self-care': 'Self-care' };
let firstLoad = true;

const isFiltered = () => Boolean(searchInput.value.trim() || levelSelect.value);

async function load() {
  listBox.setAttribute('aria-busy', 'true');
  try {
    const data = await api('/api/history', {
      params: { q: searchInput.value.trim(), level: levelSelect.value },
    });
    renderInsights(data.stats || {});
    renderList(data.items || []);
  } catch (error) {
    insights.hidden = true;
    listBox.innerHTML = `
      ${errorState(`Could not load history. ${error.message}`)}
      <p class="mt-3"><button class="button" type="button" id="retry-history">Try again</button></p>`;
    $('#retry-history').addEventListener('click', load);
  } finally {
    listBox.removeAttribute('aria-busy');
    firstLoad = false;
  }
}

/* --- Insights -------------------------------------------------------------- */
function renderInsights(stats) {
  const total = stats.total || 0;
  clearButton.disabled = total === 0;
  if (!total) { insights.hidden = true; return; }

  const byLevel = stats.by_level || {};
  const needingCare = (byLevel.emergency || 0) + (byLevel.urgent || 0);
  const timeline = stats.timeline || [];
  const peak = Math.max(1, ...timeline.map((day) => day.n));
  const recent = timeline.reduce((sum, day) => sum + day.n, 0);
  const symptoms = stats.common_symptoms || [];
  const symptomPeak = Math.max(1, ...symptoms.map((item) => item.n));

  insights.innerHTML = `
    <section class="insight" aria-label="Triage mix">
      <div class="insight-head"><h2>Assessments</h2><span>${needingCare} needed care</span></div>
      <div class="kpi"><strong data-kpi="${total}">${total}</strong><span>in total</span></div>
      <div class="dist" role="img" aria-label="${Object.entries(LEVEL_LABELS).map(([key, label]) => `${label}: ${byLevel[key] || 0}`).join(', ')}">
        ${Object.keys(LEVEL_LABELS).filter((key) => byLevel[key]).map((key) => `
          <span class="dist-seg dist-seg--${key}" style="width:${percent(byLevel[key] / total)}"></span>`).join('')}
      </div>
      <ul class="legend">
        ${Object.entries(LEVEL_LABELS).map(([key, label]) => `
          <li><i class="dist-seg--${key}"></i>${label}<b>${byLevel[key] || 0}</b></li>`).join('')}
      </ul>
    </section>

    <section class="insight" aria-label="Activity over the last ${timeline.length} days">
      <div class="insight-head"><h2>Last ${timeline.length} days</h2><span>${plural(recent, 'assessment')}</span></div>
      <div class="spark" role="img" aria-label="${plural(recent, 'assessment')} in the last ${timeline.length} days">
        ${timeline.map((day) => `
          <div class="spark-bar ${day.n ? 'has-value' : ''}" title="${escapeHtml(formatDate(day.date, false))}: ${day.n}">
            <i style="height:${day.n ? Math.max(8, Math.round((day.n / peak) * 100)) : 3}%"></i>
          </div>`).join('')}
      </div>
      <div class="spark-axis">
        <span>${escapeHtml(formatDate(timeline[0]?.date, false))}</span><span>Today</span>
      </div>
    </section>

    <section class="insight" aria-label="Most reported symptoms">
      <div class="insight-head"><h2>Most reported</h2><span>symptoms</span></div>
      ${symptoms.length ? `<div>${symptoms.map((item) => `
        <div class="contribution">
          <span>${escapeHtml(item.symptom)}</span>
          <div class="contribution-bar"><i style="width:${percent(item.n / symptomPeak)}"></i></div>
          <code>${item.n}</code>
        </div>`).join('')}</div>` : '<p class="field-hint">No symptoms recognised yet.</p>'}
    </section>`;

  const wasHidden = insights.hidden;
  insights.hidden = false;
  if (!wasHidden && !firstLoad) return; // refreshing after a filter: no replay

  staggerIn(insights.children, { stagger: 0.08 });
  growBars(insights);
  const kpi = $('[data-kpi]', insights);
  if (kpi) countUp(kpi, kpi.dataset.kpi);
  if (canAnimate) {
    gsap.fromTo(insights.querySelectorAll('.spark-bar i'),
      { scaleY: 0 },
      { scaleY: 1, duration: 0.6, ease: EASE.soft, stagger: 0.025, delay: 0.15, clearProps: 'transform' });
  }
}

/* --- List ------------------------------------------------------------------ */
function renderList(items) {
  if (!items.length) {
    const filtered = isFiltered();
    listBox.innerHTML = `
      <div class="empty">
        <div class="empty-art" aria-hidden="true">
          <svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="24" cy="24" r="17"/><path d="M24 15v9l6 4"/></svg>
        </div>
        <h3>${filtered ? 'Nothing matched' : 'No assessments yet'}</h3>
        <p>${filtered
          ? 'Try a different search or clear the filter.'
          : 'Once you describe symptoms on the Assess or Checker page, each assessment is saved here.'}</p>
        ${filtered
          ? '<p class="mt-2"><button class="button" type="button" id="reset-filters">Clear filters</button></p>'
          : '<p class="mt-2"><a class="button button--primary" href="/assess">Start an assessment</a></p>'}
      </div>`;
    $('#reset-filters')?.addEventListener('click', () => {
      searchInput.value = '';
      levelSelect.value = '';
      load();
    });
    return;
  }

  listBox.innerHTML = `
    <p class="result-count mb-3">${plural(items.length, 'assessment')}${isFiltered() ? ' matching' : ''}</p>
    ${items.map((item) => `
      <article class="history-row history-row--${escapeHtml(item.triage_level)}" data-id="${escapeHtml(item.id)}">
        <div class="history-main">
          <div class="history-top">
            <span class="pill pill--${escapeHtml(item.triage_level)}">${escapeHtml(LEVEL_LABELS[item.triage_level] || item.triage_level)}</span>
            <time datetime="${escapeHtml(item.created_at)}">${escapeHtml(formatDate(item.created_at))}</time>
            ${item.source === 'checker' ? '<span class="pill pill--muted">checker</span>' : ''}
            ${item.has_images ? '<span class="pill pill--image">◈ image</span>' : ''}
          </div>
          <p class="history-message">${escapeHtml(item.message)}</p>
          ${item.symptoms?.length ? `<div class="tags">${item.symptoms.map((s) => `<span class="tag tag--match">${escapeHtml(s)}</span>`).join('')}</div>` : ''}
          ${item.top_condition ? `<p class="history-top-condition">Leading match: <strong>${escapeHtml(item.top_condition)}</strong>${item.top_score != null ? ` · ${Number(item.top_score).toFixed(2)}` : ''}</p>` : ''}
          ${item.note ? `<p class="history-note">${escapeHtml(item.note)}</p>` : ''}
        </div>
        <div class="history-actions">
          <button class="button button--ghost" type="button" data-view="${escapeHtml(item.id)}">View</button>
          <button class="icon-button" type="button" data-delete="${escapeHtml(item.id)}" aria-label="Delete this assessment">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/></svg>
          </button>
        </div>
      </article>`).join('')}`;

  if (firstLoad) staggerIn(listBox.querySelectorAll('.history-row'), { stagger: 0.04 });
}

/* --- Detail modal ------------------------------------------------------------ */
async function openDetail(recordId) {
  modalTitle.textContent = 'Assessment detail';
  modalBody.innerHTML = '<div class="skeleton h-20"></div><div class="skeleton h-44"></div>';
  modalFoot.hidden = true;
  modal.open();

  try {
    const record = await api(`/api/history/${recordId}`);
    const data = record.payload;
    modalTitle.textContent = formatDate(record.created_at);

    const candidates = (data.explanation?.candidates || []).map(candidateCard).join('');
    const evidence = (data.evidence || []).map((document) => evidenceCard(document)).join('');

    modalBody.innerHTML = `
      <p class="detail-note">You described: “${escapeHtml(record.message)}”</p>
      ${triageBanner(data.triage)}
      <div class="card p-4 report-prose">${proseHtml(data.response)}</div>

      <form class="note-editor card p-4" id="note-form" novalidate>
        <label class="field">
          <span class="field-label">Your note</span>
          <textarea class="input" id="note" rows="2" maxlength="${LIMITS.note}"
                    placeholder="e.g. Saw the GP on Tuesday — told to rest and come back if the fever returns.">${escapeHtml(record.note || '')}</textarea>
        </label>
        <div class="note-editor-actions">
          <span class="field-hint char-count" id="note-count"></span>
          <button class="button" type="submit" id="note-save">Save note</button>
        </div>
      </form>

      ${candidates ? `<div class="section-label"><span>Ranked conditions</span></div>${candidates}` : ''}
      ${reliefPanel(data.relief)}
      ${evidence ? `<div class="section-label"><span>Evidence used</span></div>${evidence}` : ''}`;

    modalFoot.innerHTML = `
      <a class="button" href="/history/${encodeURIComponent(record.id)}/report">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9V3h12v6M6 17H4v-6h16v6h-2M8 14h8v7H8z"/></svg>
        Printable report
      </a>
      <button class="button button--primary" type="button" data-close>Done</button>`;
    modalFoot.hidden = false;

    bindCharCount($('#note'), $('#note-count'), LIMITS.note);
    $('#note-form').addEventListener('submit', (event) => saveNote(event, record.id));
    staggerIn(modalBody.children, { stagger: 0.04 });
    growBars(modalBody);
  } catch (error) {
    modalBody.innerHTML = errorState(error.message);
  }
}

async function saveNote(event, recordId) {
  event.preventDefault();
  const button = $('#note-save');
  setLoading(button, true);
  try {
    await api(`/api/history/${recordId}`, { method: 'PATCH', json: { note: $('#note').value } });
    setLoading(button, false);
    flashSuccess(button, 'Saved ✓', 'Save note');
    load();
  } catch (error) {
    setLoading(button, false);
    toast(error.message, { type: 'error' });
  }
}

/* --- Delete (two-step confirm, no blocking dialog) ---------------------------- */
function armConfirm(node, onArm, onDisarm) {
  if (node.dataset.confirming === 'true') return true;
  node.dataset.confirming = 'true';
  onArm();
  setTimeout(() => {
    if (!node.isConnected) return;
    node.dataset.confirming = 'false';
    onDisarm();
  }, 4000);
  return false;
}

listBox.addEventListener('click', async (event) => {
  const view = event.target.closest('[data-view]');
  if (view) { openDetail(view.dataset.view); return; }

  const remove = event.target.closest('[data-delete]');
  if (!remove) return;

  const confirmed = armConfirm(remove,
    () => { remove.classList.add('icon-button--danger'); toast('Press delete again to confirm.'); },
    () => remove.classList.remove('icon-button--danger'));
  if (!confirmed) return;

  const row = remove.closest('.history-row');
  try {
    await api(`/api/history/${remove.dataset.delete}`, { method: 'DELETE' });
    toast('Assessment deleted.', { type: 'success' });
    if (canAnimate) {
      gsap.to(row, { opacity: 0, x: 24, duration: 0.25, ease: 'power2.in', onComplete: load });
    } else {
      load();
    }
  } catch (error) {
    toast(error.message, { type: 'error' });
  }
});

clearButton.addEventListener('click', async () => {
  const confirmed = armConfirm(clearButton,
    () => { clearButton.textContent = 'Click again to confirm'; },
    () => { clearButton.textContent = 'Clear all'; });
  if (!confirmed) return;

  setLoading(clearButton, true);
  try {
    const data = await api('/api/history', { method: 'DELETE' });
    toast(`Deleted ${plural(data.deleted || 0, 'assessment')}.`, { type: 'success' });
  } catch (error) {
    toast(error.message, { type: 'error' });
  } finally {
    setLoading(clearButton, false);
    clearButton.dataset.confirming = 'false';
    clearButton.textContent = 'Clear all';
    load();
  }
});

searchInput.addEventListener('input', debounce(load));
levelSelect.addEventListener('change', load);

load();
