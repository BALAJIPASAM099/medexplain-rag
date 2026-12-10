/* One fetch wrapper for the JSON API: CSRF header, consistent errors. */

const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || '';

export class ApiError extends Error {
  constructor(message, { status = 0, field = null, code = null } = {}) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.field = field;
    this.code = code;
  }
}

/**
 * @param {string} path              e.g. '/api/history'
 * @param {object} [options]
 * @param {string} [options.method]
 * @param {object} [options.params]  query string values (empty ones are dropped)
 * @param {object} [options.json]    JSON body
 * @param {FormData} [options.form]  multipart body
 */
export async function api(path, { method = 'GET', params, json, form } = {}) {
  const url = new URL(path, window.location.origin);
  for (const [key, value] of Object.entries(params || {})) {
    if (value !== undefined && value !== null && value !== '') url.searchParams.set(key, value);
  }

  const headers = { Accept: 'application/json' };
  if (method !== 'GET') headers['X-CSRFToken'] = csrfToken;
  if (json !== undefined) headers['Content-Type'] = 'application/json';

  let response;
  try {
    response = await fetch(url, {
      method,
      headers,
      credentials: 'same-origin',
      body: json !== undefined ? JSON.stringify(json) : form,
    });
  } catch {
    throw new ApiError('Could not reach the server. Check your connection and try again.');
  }

  let data = null;
  try { data = await response.json(); } catch { /* non-JSON error body */ }

  if (response.status === 401 && data?.code === 'auth') {
    // Signed out (or the session ended): send them to sign in and back here.
    const next = encodeURIComponent(window.location.pathname + window.location.search);
    window.location.assign(`/login?next=${next}`);
  }

  if (!response.ok) {
    throw new ApiError(data?.error || `The request failed (${response.status}).`, {
      status: response.status, field: data?.field, code: data?.code,
    });
  }
  return data;
}
