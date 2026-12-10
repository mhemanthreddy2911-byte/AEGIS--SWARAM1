const API = process.env.NEXT_PUBLIC_API_URL || (process.env.NODE_ENV === 'production' ? '' : 'http://localhost:8000');
const WS = process.env.NEXT_PUBLIC_WS_URL || 'ws://localhost:8000/ws/telemetry';
export { API, WS };

function token() { return typeof window !== 'undefined' ? localStorage.getItem('aegis_token') || '' : ''; }
export async function api(path: string, opts: RequestInit = {}) {
  const res = await fetch(`${API}${path}`, { ...opts, headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token()}`, ...(opts.headers || {}) } });
  if (!res.ok) { const t = await res.text(); throw new Error(`${res.status}: ${t}`); }
  const ct = res.headers.get('content-type') || '';
  return ct.includes('csv') ? res.text() : res.json();
}
export const post = (p: string, b: unknown) => api(p, { method: 'POST', body: JSON.stringify(b) });
export const get = (p: string) => api(p);
