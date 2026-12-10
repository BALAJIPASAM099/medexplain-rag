/* Result renderers shared by the chat inspector, the checker and the history
   detail: ranked condition cards, evidence cards, and the generated answer. */
import { escapeHtml, percent } from '../lib/dom.js';

function meterClass(label) {
  if (label === 'strong match') return 'meter-fill--strong';
  if (label === 'possible match') return 'meter-fill--possible';
  return 'meter-fill--weak';
}

export const citePill = (id) => (
  `<span class="cite" data-cite="${escapeHtml(id)}" role="button" tabindex="0">${escapeHtml(id)}</span>`
);

/** The generated answer as paragraphs; [kb-001] references become pills. */
export function proseHtml(text, { citations = false } = {}) {
  let html = escapeHtml(text || '');
  if (citations) html = html.replace(/\[(kb-\d{3})\]/g, (_match, id) => citePill(id));
  return html.split(/\n{2,}/).map((paragraph) => `<p>${paragraph.replace(/\n/g, '<br>')}</p>`).join('');
}

function breakdownRow(name, part, isPenalty = false) {
  const weighted = isPenalty ? part.value : part.value * part.weight;
  return `
    <div class="breakdown-row ${isPenalty ? 'breakdown-row--penalty' : ''}">
      <b>${escapeHtml(name)}</b>
      <div class="breakdown-bar"><i style="width:${percent(part.value)}"></i></div>
      <code>${isPenalty ? '−' : ''}${weighted.toFixed(2)}</code>
      <div class="breakdown-detail">${escapeHtml(part.detail)}${part.weight ? ` · weight ${part.weight}` : ''}</div>
    </div>`;
}

function whyBody(candidate) {
  const b = candidate.breakdown;
  const sources = candidate.evidence || [];
  return `
    <p class="why-reasoning">${escapeHtml(candidate.reasoning)}</p>
    ${b ? `
      <div class="breakdown">
        ${breakdownRow('Coverage', b.coverage)}
        ${breakdownRow('Specificity', b.specificity)}
        ${breakdownRow('Evidence', b.evidence)}
        ${b.penalty?.value > 0 ? breakdownRow('Penalty', b.penalty, true) : ''}
      </div>` : ''}
    ${sources.length ? `
      <div class="breakdown">
        <div class="section-label"><span>Supporting sources</span></div>
        ${sources.map((source) => `
          <div class="evidence-foot">
            ${citePill(source.id)}
            <span class="evidence-source">${escapeHtml(source.title)}</span>
          </div>`).join('')}
      </div>` : ''}`;
}

/** One ranked condition: score, supporting / denied / missing symptoms, and why. */
export function candidateCard(candidate, index) {
  const matched = (candidate.matched_symptoms || [])
    .map((m) => `<span class="tag ${m.from_image ? 'tag--image' : 'tag--match'}">${escapeHtml(m.reported)}</span>`).join('');
  const denied = (candidate.contradicting_symptoms || [])
    .map((s) => `<span class="tag tag--denied">${escapeHtml(s)}</span>`).join('');
  const missing = (candidate.missing_symptoms || [])
    .map((s) => `<span class="tag tag--missing">${escapeHtml(s)}</span>`).join('');
  const tags = matched + denied + missing;

  return `
    <article class="card ${index === 0 ? 'card--top' : ''}">
      <div class="card-head">
        <span class="rank">${index + 1}</span>
        <div class="card-title">
          <h3>${escapeHtml(candidate.condition)}</h3>
          <p>${escapeHtml(candidate.confidence_label)}${candidate.onset ? ` · ${escapeHtml(candidate.onset)} onset` : ''}</p>
        </div>
        <span class="score">${Number(candidate.score).toFixed(2)}</span>
      </div>
      <div class="meter">
        <div class="meter-track">
          <div class="meter-fill ${meterClass(candidate.confidence_label)}" style="width:${percent(candidate.score)}"></div>
        </div>
        <div class="meter-label">
          <span>${escapeHtml(candidate.confidence_note || '')}</span><span>${percent(candidate.score)}</span>
        </div>
      </div>
      ${tags ? `<div class="tags">${tags}</div>` : ''}
      <details class="why">
        <summary>Why this was suggested</summary>
        <div class="why-body">${whyBody(candidate)}</div>
      </details>
    </article>`;
}

/** One retrieved document. `anchor` gives it an id that citation pills jump to. */
export function evidenceCard(document, { anchor = false } = {}) {
  const score = Number(document.score);
  return `
    <article class="card evidence-card" ${anchor ? `id="doc-${escapeHtml(document.id)}"` : ''}>
      <div class="evidence-head">
        <h3>${escapeHtml(document.title)}</h3>
        <span class="evidence-id">${escapeHtml(document.id)}</span>
      </div>
      <p>${escapeHtml(document.content)}</p>
      <div class="evidence-foot">
        ${Number.isFinite(score) ? `
          <span class="similarity" title="Cosine similarity to your query">
            <i style="--pct:${percent(Math.max(0, score))}"></i>${score.toFixed(3)}
          </span>` : '<span></span>'}
        <span class="evidence-source">${escapeHtml(document.source || '')}</span>
      </div>
    </article>`;
}

export function emptyState(title, text, extra = '') {
  return `<div class="empty"><h3>${escapeHtml(title)}</h3><p>${escapeHtml(text)}</p>${extra}</div>`;
}

export function errorState(message) {
  return `
    <div class="callout callout--danger" role="alert">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 9v4M12 17h.01M10.3 3.9L2 18a2 2 0 001.7 3h16.6A2 2 0 0022 18L13.7 3.9a2 2 0 00-3.4 0z"/></svg>
      <p>${escapeHtml(message)}</p>
    </div>`;
}
