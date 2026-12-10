/* Triage banner, shared by the chat, the checker and the history detail. */
import { escapeHtml } from '../lib/dom.js';

const ICONS = {
  emergency: '<path d="M12 9v4M12 17h.01M10.3 3.9L2 18a2 2 0 001.7 3h16.6A2 2 0 0022 18L13.7 3.9a2 2 0 00-3.4 0z"/>',
  urgent: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  routine: '<path d="M8 2v3M16 2v3M3 9h18"/><rect x="3" y="5" width="18" height="16" rx="2"/>',
  'self-care': '<path d="M20.8 5.6a5.5 5.5 0 00-7.8 0L12 6.6l-1-1a5.5 5.5 0 10-7.8 7.8l8.8 8.8 8.8-8.8a5.5 5.5 0 000-7.8z"/>',
};

export function triageBanner(triage) {
  if (!triage) return '';
  const icon = ICONS[triage.level] || ICONS.routine;
  const triggers = (triage.triggers || []).filter(Boolean);
  return `
    <div class="triage triage--${escapeHtml(triage.level)}" role="${triage.level === 'emergency' ? 'alert' : 'note'}">
      <svg class="triage-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icon}</svg>
      <div class="triage-text">
        <strong>${escapeHtml(triage.headline)}</strong>
        <span>${escapeHtml(triage.action)}</span>
        ${triggers.length ? `<div class="triage-triggers">${triggers.map((t) => `<span>${escapeHtml(t)}</span>`).join('')}</div>` : ''}
      </div>
    </div>`;
}
