/* Over-the-counter relief panel, shared by the chat, checker and history. */
import { escapeHtml } from '../lib/dom.js';

const WARNING_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 9v4M12 17h.01M10.3 3.9L2 18a2 2 0 001.7 3h16.6A2 2 0 0022 18L13.7 3.9a2 2 0 00-3.4 0z"/></svg>';

const medicineUrl = (id) => `/medicines/${encodeURIComponent(id)}`;

function bulletBlock(kind, title, items) {
  if (!items?.length) return '';
  return `
    <div class="relief-block relief-block--${kind}">
      <p class="eyebrow">${title}</p>
      <ul>${items.map((item) => `<li>${escapeHtml(item)}</li>`).join('')}</ul>
    </div>`;
}

function optionCard(option) {
  const brands = option.common_brands?.length ? ` · ${option.common_brands.map(escapeHtml).join(', ')}` : '';
  return `
    <article class="card relief-card">
      <div class="card-head">
        <div class="card-title">
          <h3><a href="${medicineUrl(option.id)}">${escapeHtml(option.name)}</a></h3>
          <p>${escapeHtml(option.drug_class || '')}${brands}</p>
        </div>
        <span class="pill pill--otc">OTC</span>
      </div>
      <p class="relief-why">${escapeHtml(option.why_suggested)}</p>
      <div class="relief-dose">
        <p class="eyebrow">Adult dose</p>
        <p>${escapeHtml(option.adult_dose || 'See label')}</p>
      </div>
      ${bulletBlock('danger', 'Do not use if', option.do_not_use_if)}
      ${bulletBlock('warn', 'Cautions', option.cautions)}
      <a class="relief-more" href="${medicineUrl(option.id)}">Full details, interactions and when to stop →</a>
    </article>`;
}

function prescriptionCard(note) {
  return `
    <article class="card relief-card relief-card--rx">
      <div class="card-head">
        <div class="card-title">
          <h3><a href="${medicineUrl(note.id)}">${escapeHtml(note.name)}</a></h3>
          <p>${escapeHtml(note.drug_class || '')}</p>
        </div>
        <span class="pill pill--rx">Rx</span>
      </div>
      <p class="relief-why">${escapeHtml(note.why_prescription)}</p>
    </article>`;
}

export function reliefPanel(relief) {
  if (!relief) return '';

  if (relief.suppressed) {
    return `
      <div class="section-label"><span>What may help</span></div>
      <div class="callout callout--danger">${WARNING_ICON}<p>${escapeHtml(relief.reason)}</p></div>`;
  }

  const parts = [];

  if (relief.options?.length) {
    parts.push('<div class="section-label"><span>What may help</span><span>over the counter</span></div>');
    parts.push(relief.options.map(optionCard).join(''));
  } else {
    parts.push(`
      <div class="section-label"><span>What may help</span></div>
      <div class="empty"><h3>No over-the-counter option matched</h3>
      <p>Nothing in the reference lines up closely enough with what you described to suggest responsibly. A pharmacist can help in person.</p></div>`);
  }

  if (relief.excluded?.length) {
    parts.push(`
      <div class="section-label"><span>Filtered out for you</span></div>
      <div class="card p-3">
        ${relief.excluded.map((item) => `
          <div class="excluded-row">
            <strong>${escapeHtml(item.name)}</strong>
            <p>${item.reasons.map(escapeHtml).join(' ')}</p>
          </div>`).join('')}
        ${relief.profile_applied ? `<p class="chain-sub mt-2">Based on: ${escapeHtml(relief.profile_applied)}</p>` : ''}
      </div>`);
  }

  if (relief.prescription_notes?.length) {
    parts.push('<div class="section-label"><span>Prescription only</span><span>not suggested</span></div>');
    parts.push(relief.prescription_notes.map(prescriptionCard).join(''));
  }

  if (relief.disclaimer) parts.push(`<p class="note">${escapeHtml(relief.disclaimer)}</p>`);
  return parts.join('');
}
