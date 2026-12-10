'use client';
import { useCallback, useEffect, useMemo, useState } from 'react';
import dynamic from 'next/dynamic';
import { useLiveQuery } from 'dexie-react-hooks';
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, PieChart, Pie, Cell } from 'recharts';
import { API, WS, get, post } from '@/lib/api';
import { db, packetPreview } from '@/lib/db';
import { useStore } from '@/store/useStore';

const MapView = dynamic(() => import('@/components/MapView'), { ssr: false, loading: () => <div className="flex h-full items-center justify-center text-cyan-300">Initializing tactical map…</div> });

const NAV = [
  { id: 'map', label: 'Command Map', icon: '◎' }, { id: 'fleet', label: 'Fleet & Convoy Ops', icon: '⬢' },
  { id: 'warehouses', label: 'Warehouses & Inventory', icon: '▣' }, { id: 'orders', label: 'Orders & Triage', icon: '☰' },
  { id: 'field', label: 'Field Responder', icon: '⌖' }, { id: 'analytics', label: 'Analytics & Audit', icon: '▦' },
] as const;

const CHAOS = [
  { id: 'flood_surge', label: '🌊 Flash Flood Surge' }, { id: 'bridge_collapse', label: '🌉 Bridge Collapse' },
  { id: 'sos_spike', label: '🆘 Mass SOS Spike' }, { id: 'breakdown', label: '🔧 Vehicle Breakdown' },
  { id: 'comms_blackout', label: '📡 Comms Blackout' },
];

const badge = (s: string) => s === 'delivered' ? 'bg-emerald-500/20 text-emerald-300' : s === 'en_route' ? 'bg-cyan-500/20 text-cyan-300' : s === 'broken' || s === 'pending' ? 'bg-red-500/20 text-red-300' : 'bg-amber-500/20 text-amber-300';

export default function Page() {
  const S = useStore();
  const [email, setEmail] = useState('admin@aegis.local'); const [pw, setPw] = useState('admin123'); const [err, setErr] = useState('');
  const [msg, setMsg] = useState("Sector 7 school flooded 4ft, 180 people trapped, 12 diabetic patients need insulin and drinking water, north bridge gone");
  const [parsed, setParsed] = useState<any>(null); const [toast, setToast] = useState('');
  const [newOrder, setNewOrder] = useState({ shelter_id: 1, title: '', weight_kg: 200, priority: 'high' });
  const [alertFilter, setAlertFilter] = useState('all');
  const packets = useLiveQuery(() => db.packets.orderBy('created_at').toArray(), []) || [];
  const isAdmin = S.user?.role === 'admin';

  const refresh = useCallback(async () => {
    try {
      const [v, w, sh, o, hz, g, au, al, an, h] = await Promise.all([
        get('/api/vehicles'), get('/api/warehouses'), get('/api/shelters'), get('/api/orders'),
        get('/api/hazards'), get('/api/graph'), get('/api/audit?limit=60'), get('/api/alerts'), get('/api/analytics').catch(() => null), get('/api/health').catch(() => null),
      ]);
      S.set({ vehicles: v, warehouses: w, shelters: sh, orders: o, hazards: hz, graph: g, audit: au, alerts: al, analytics: an, blackout: !!h?.comms_blackout });
      for (const veh of v.filter((x: any) => x.route?.length)) await db.routes.put({ vehicle_callsign: veh.callsign, path: veh.route, updated_at: new Date().toISOString() }).catch(() => {});
    } catch { /* offline — Dexie cache remains visible */ }
  }, []); // eslint-disable-line

  useEffect(() => { if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {}); }, []);

  useEffect(() => {
    const tok = localStorage.getItem('aegis_token');
    if (tok) { S.set({ token: tok }); get('/api/auth/me').then((u) => S.set({ user: u })).catch(() => localStorage.removeItem('aegis_token')); }
  }, []); // eslint-disable-line

  useEffect(() => {
    if (!S.user) return; refresh();
    const id = setInterval(refresh, 4000);
    let ws: WebSocket | null = null;
    try {
      ws = new WebSocket(WS);
      ws.onmessage = (e) => { try { const m = JSON.parse(e.data); S.pushFeed(m); if (['dispatch','chaos','hazard','nlp_order'].includes(m.type)) { setToast(JSON.stringify(m).slice(0, 160)); refresh(); } } catch {} };
    } catch {}
    return () => { clearInterval(id); ws?.close(); };
  }, [S.user]); // eslint-disable-line

  async function login() {
    try {
      const r = await fetch(`${API}/api/auth/login`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, password: pw }) });
      if (!r.ok) throw new Error(await r.text());
      const d = await r.json(); localStorage.setItem('aegis_token', d.access_token); S.set({ token: d.access_token, user: d.user });
    } catch (e: any) { setErr(e.message); }
  }

  const chaos = async (scenario: string) => { try { const r = await post('/api/simulate/chaos', { scenario }); setToast(`${scenario}: ${r.detail} rerouted=${(r.rerouted || []).join(',') || '—'}`); refresh(); } catch (e: any) { setToast('Chaos failed (admin only): ' + e.message); } };
  const parseMsg = async () => { try { const r = await post('/api/nlp/intake', { message: msg }); setParsed(r); setToast(`NLP → ${r.code} dispatched: ${JSON.stringify(r.dispatched).slice(0, 140)}`); refresh(); } catch (e: any) { setToast(e.message); } };
  const dispatch = async () => { try { const r = await post('/api/swarm/dispatch', { order_ids: [] }); setToast(`Auction complete: ${JSON.stringify(r.dispatched).slice(0, 180)}`); refresh(); } catch (e: any) { setToast(e.message); } };

  const queueOrSend = async (kind: string, payload: any) => {
    if (S.offlineSim || S.blackout) {
      await db.packets.add({ kind, payload, created_at: new Date().toISOString(), synced: false });
      setToast(`Offline-queued ${kind} (LoRa preview: ${packetPreview(kind, payload)})`);
    } else {
      if (kind === 'sos') await post('/api/offline/sync', { packets: [{ kind: 'sos', ...payload }] });
      else if (kind === 'hazard_report') await post('/api/offline/sync', { packets: [{ kind: 'hazard_report', ...payload }] });
      else await post('/api/offline/sync', { packets: [{ kind: 'delivery_log', ...payload }] });
      setToast(`${kind} synced`); refresh();
    }
  };

  const syncNow = async () => {
    const pending = packets.filter((p) => !p.synced);
    const body = { packets: pending.map((p) => ({ kind: p.kind, ...p.payload })) };
    const r = await post('/api/offline/sync', body);
    for (const p of pending) await db.packets.update(p.id!, { synced: true });
    setToast(`Mesh sync reconciled ${pending.length} packets: ${(r.applied || []).join('; ')}`); refresh();
  };

  const exportReport = async (fmt: string) => {
    const tok = localStorage.getItem('aegis_token');
    if (fmt === 'print') { window.print(); return; }
    const res = await fetch(`${API}/api/report?fmt=${fmt}`, { headers: { Authorization: `Bearer ${tok}` } });
    const blob = await res.blob(); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = `aegis-mission-report.${fmt === 'csv' ? 'csv' : 'json'}`; a.click();
  };

  const criticalAlerts = useMemo(() => S.alerts.filter((a: any) => a.level === 'critical' && !a.read), [S.alerts]);
  const filteredAlerts = S.alerts.filter((a: any) => alertFilter === 'all' || a.kind === alertFilter || a.level === alertFilter);

  if (!S.user) return (
    <main className="flex min-h-screen items-center justify-center bg-[#0B0F19] p-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-700 bg-[#111827] p-8 shadow-2xl">
        <div className="text-3xl font-black tracking-widest text-cyan-300">AEGIS<span className="text-emerald-400">-SWARM</span></div>
        <p className="mt-1 text-sm text-slate-400">Autonomous Emergency Response &amp; Supply Chain Command</p>
        <label className="mt-6 block text-xs uppercase text-slate-400">Email</label>
        <input value={email} onChange={(e) => setEmail(e.target.value)} className="mt-1 w-full rounded bg-slate-900 px-3 py-2 ring-1 ring-slate-700" />
        <label className="mt-4 block text-xs uppercase text-slate-400">Password</label>
        <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && login()} className="mt-1 w-full rounded bg-slate-900 px-3 py-2 ring-1 ring-slate-700" />
        {err && <p className="mt-2 text-sm text-red-400">{err}</p>}
        <button onClick={login} className="mt-6 w-full rounded bg-emerald-500 py-2.5 font-bold text-slate-950 hover:bg-emerald-400">Enter Command</button>
        <div className="mt-4 space-y-1 text-xs text-slate-500">
          <p>Admin: admin@aegis.local / admin123</p><p>Operator: operator@aegis.local / operator123</p><p>Field: field@aegis.local / field123</p>
        </div>
      </div>
    </main>
  );

  return (
    <div className="flex h-screen overflow-hidden bg-[#0B0F19]">
      {/* Left rail */}
      <aside className="no-print flex w-16 shrink-0 flex-col bg-[#111827] ring-1 ring-slate-800 md:w-56">
        <div className="p-3 md:p-4"><div className="text-sm font-black tracking-widest text-cyan-300 md:text-lg">AEGIS<span className="text-emerald-400">-SWARM</span></div>
        <div className="mt-1 hidden text-[11px] text-slate-500 md:block">{S.user?.email} · {S.user?.role}</div></div>
        <nav className="flex-1 space-y-1 p-2">
          {NAV.map((n) => (
            <button key={n.id} title={n.label} onClick={() => S.set({ section: n.id as any })} className={`flex w-full items-center gap-2 rounded px-3 py-2.5 text-left text-sm ${S.section === n.id ? 'bg-cyan-500/15 text-cyan-200 ring-1 ring-cyan-500/40' : 'text-slate-300 hover:bg-slate-800'}`}>
              <span>{n.icon}</span><span className="hidden md:inline">{n.label}</span>
            </button>
          ))}
        </nav>
        <div className="p-3 text-[11px] text-slate-500">
          <div>{S.blackout ? '📡 COMMS BLACKOUT' : '● LIVE'} · {S.offlineSim ? 'OFFLINE MODE' : 'online'}</div>
          <button onClick={() => { localStorage.removeItem('aegis_token'); S.set({ user: null, token: '' }); }} className="mt-2 rounded bg-slate-800 px-3 py-1.5 text-slate-200 hover:bg-slate-700">Sign out</button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="no-print flex flex-wrap items-center gap-2 border-b border-slate-800 bg-[#111827] px-4 py-2">
          <span className="text-sm font-semibold text-slate-200">Tactical Command — {NAV.find((n) => n.id === S.section)?.label}</span>
          <span className="rounded bg-emerald-500/15 px-2 py-0.5 text-xs text-emerald-300">{S.vehicles.filter((v: any) => v.status === 'en_route').length} convoys moving</span>
          <span className="rounded bg-red-500/15 px-2 py-0.5 text-xs text-red-300">{S.hazards.filter((h: any) => h.active).length} active hazards</span>
          <span className="rounded bg-amber-500/15 px-2 py-0.5 text-xs text-amber-300">{criticalAlerts.length} critical alerts</span>
          <div className="ml-auto flex gap-2">
            <button onClick={dispatch} className="rounded bg-cyan-500 px-3 py-1.5 text-xs font-bold text-slate-950 hover:bg-cyan-400">▶ Run Swarm Auction</button>
            <button onClick={refresh} className="rounded bg-slate-800 px-3 py-1.5 text-xs hover:bg-slate-700">↻ Refresh</button>
          </div>
        </header>

        {toast && <div className="no-print break-words bg-slate-900 px-4 py-1.5 text-xs text-cyan-200 ring-1 ring-slate-800">{toast}<button className="ml-3 text-slate-500" onClick={() => setToast('')}>✕</button></div>}
        {criticalAlerts[0] && <button onClick={() => S.set({ section: 'analytics' })} className="pulse-critical no-print bg-red-600 px-4 py-2 text-left text-sm font-bold text-white">🚨 {criticalAlerts[0].title} — {criticalAlerts[0].body}</button>}

        <main className="min-h-0 flex-1 overflow-auto scroll-thin">
          {S.section === 'map' && (
            <div className="flex h-full flex-col lg:flex-row">
              <div className="relative min-h-[420px] flex-1">
                <MapView vehicles={S.vehicles} warehouses={S.warehouses} shelters={S.shelters} hazards={S.hazards} graph={S.graph} />
                <div className="absolute left-3 top-3 space-y-1 rounded bg-[#0B0F19]/85 p-2 text-[11px] text-slate-300 ring-1 ring-slate-700">
                  <div>🟢 truck/warehouse &nbsp; 🔵 route &nbsp; 🔴 hazard/closed</div><div>🛥 boat 🛸 drone 🚑 ambulance · pulsing = critical shelter</div>
                </div>
              </div>
              <aside className="no-print flex w-full shrink-0 flex-col border-t border-slate-800 bg-[#0E1626] lg:w-96 lg:border-l lg:border-t-0">
                <div className="border-b border-slate-800 p-3">
                  <div className="text-xs font-bold uppercase tracking-wider text-cyan-300">🤖 Live Swarm Thought &amp; Decision Stream</div>
                  <p className="mt-1 text-[11px] text-slate-500">Every agent action with trigger, alternatives &amp; plain-English justification.</p>
                </div>
                <div className="scroll-thin min-h-0 flex-1 space-y-2 overflow-y-auto p-3">
                  {S.feed.slice(0, 12).map((f: any, i: number) => <div key={i} className="rounded bg-slate-900 p-2 text-[11px] text-cyan-200 ring-1 ring-slate-800">{f.type}: {JSON.stringify(f).slice(0, 180)}</div>)}
                  {S.audit.slice(0, 25).map((a: any) => (
                    <article key={a.id} className="rounded bg-[#111827] p-2.5 ring-1 ring-slate-800">
                      <div className="flex justify-between text-[11px]"><span className="font-bold text-cyan-300">{a.agent} · {a.action}</span><span className="text-slate-500">{new Date(a.created_at).toLocaleTimeString()}</span></div>
                      <p className="mt-1 text-xs text-slate-300">{a.justification}</p>
                      {!!a.alternatives?.length && <details className="mt-1 text-[11px] text-slate-500"><summary className="cursor-pointer">alternatives evaluated ({a.alternatives.length})</summary><pre className="mt-1 overflow-auto">{JSON.stringify(a.alternatives, null, 1).slice(0, 900)}</pre></details>}
                    </article>
                  ))}
                  {!S.audit.length && <p className="text-sm text-slate-500">Waiting for swarm decisions… run an auction or inject chaos.</p>}
                </div>
                <div className="border-t border-slate-800 p-3">
                  <div className="text-xs font-bold text-slate-300">📩 Field Comms / SMS Intake (NLP)</div>
                  <textarea value={msg} onChange={(e) => setMsg(e.target.value)} rows={3} className="mt-2 w-full rounded bg-slate-900 p-2 text-xs ring-1 ring-slate-700" />
                  <button onClick={parseMsg} className="mt-2 w-full rounded bg-amber-500 py-2 text-xs font-bold text-slate-950 hover:bg-amber-400">Parse → Triage Order + Hazards</button>
                  {parsed && <pre className="mt-2 max-h-40 overflow-auto rounded bg-slate-950 p-2 text-[10px] text-emerald-300">{JSON.stringify(parsed.parsed, null, 1)}</pre>}
                </div>
              </aside>
            </div>
          )}

          {S.section === 'fleet' && (
            <section className="p-4"><h2 className="text-lg font-bold">Fleet &amp; Convoy Ops</h2>
              <div className="mt-3 grid gap-3 md:grid-cols-2 xl:grid-cols-3">{S.vehicles.map((v: any) => (
                <div key={v.id} className="rounded-xl bg-[#111827] p-4 ring-1 ring-slate-800">
                  <div className="flex justify-between"><span className="font-bold">{v.callsign}</span><span className={`rounded px-2 py-0.5 text-[11px] ${badge(v.status)}`}>{v.status}</span></div>
                  <p className="mt-1 text-xs capitalize text-slate-400">{v.type.replace('_', ' ')} · node {v.node_id} · clearance {v.clearance_m}m</p>
                  <div className="mt-2 h-2 rounded bg-slate-800"><div className="h-2 rounded bg-cyan-400" style={{ width: `${v.fuel_pct}%` }} /></div>
                  <p className="mt-1 text-[11px] text-slate-500">Fuel/battery {Number(v.fuel_pct).toFixed(0)}% · payload {v.payload_capacity_kg}kg · route {(v.route || []).join(' → ') || '—'}</p>
                  {v.status === 'broken' && <button onClick={async () => { const o = S.orders.find((x: any) => x.id === v.assigned_order_id); if (o) await queueOrSend('sos', { shelter_id: o.shelter_id, title: `Relay handoff for ${o.code} (${v.callsign} broken)`, weight_kg: o.weight_kg }); }} className="mt-2 rounded bg-red-500 px-3 py-1.5 text-xs font-bold text-white">Request relay handoff</button>}
                </div>))}</div>
            </section>
          )}

          {S.section === 'warehouses' && (
            <section className="p-4"><h2 className="text-lg font-bold">Warehouses &amp; Inventory <span className="text-xs font-normal text-slate-500">(predictive depletion below)</span></h2>
              <div className="mt-3 grid gap-3 lg:grid-cols-3">{S.warehouses.map((w: any) => (
                <div key={w.id} className="rounded-xl bg-[#111827] p-4 ring-1 ring-slate-800"><div className="font-bold">{w.code} — {w.name}</div>
                  <p className="text-xs text-slate-500">cap {w.capacity} {w.cold_chain ? '· ❄ cold chain' : ''}</p>
                  <table className="mt-2 w-full text-xs">{(w.inventory || []).map((i: any) => <tr key={i.id} className="border-t border-slate-800"><td className="py-1">{i.sku}<br/><span className="text-slate-500">{i.name}{i.requires_cold_chain ? ' ❄' : ''}</span></td><td className="text-right">{i.quantity} {i.unit}</td><td className="text-right text-slate-500">burn {i.burn_rate_per_day}/d</td></tr>)}</table>
                </div>))}</div>
              {S.analytics?.stock_predictive?.length > 0 && <div className="mt-4 rounded-xl bg-amber-500/10 p-4 ring-1 ring-amber-500/40"><h3 className="font-bold text-amber-300">🔮 Predictive Stock Depletion &amp; Pre-Positioning</h3>{S.analytics.stock_predictive.map((p: any, i: number) => <p key={i} className="mt-1 text-sm text-slate-200">⚠ {p.sku} @ {p.warehouse}: {p.quantity} left ≈ {p.days_of_stock}d — {p.recommendation}</p>)}</div>}
            </section>
          )}

          {S.section === 'orders' && (
            <section className="p-4"><h2 className="text-lg font-bold">Orders &amp; Triage Queue</h2>
              <form className="mt-3 flex flex-wrap gap-2 rounded-xl bg-[#111827] p-3 ring-1 ring-slate-800" onSubmit={async (e) => { e.preventDefault(); try { await post('/api/orders', newOrder); setToast('Order created — run auction to dispatch'); refresh(); } catch (err: any) { setToast(err.message); } }}>
                <select value={newOrder.shelter_id} onChange={(e) => setNewOrder({ ...newOrder, shelter_id: +e.target.value })} className="rounded bg-slate-900 px-2 py-2 text-sm ring-1 ring-slate-700">{S.shelters.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
                <input required placeholder="Title e.g. Water for 300 people" value={newOrder.title} onChange={(e) => setNewOrder({ ...newOrder, title: e.target.value })} className="min-w-56 flex-1 rounded bg-slate-900 px-3 py-2 text-sm ring-1 ring-slate-700" />
                <input type="number" value={newOrder.weight_kg} onChange={(e) => setNewOrder({ ...newOrder, weight_kg: +e.target.value })} className="w-28 rounded bg-slate-900 px-3 py-2 text-sm ring-1 ring-slate-700" />
                <button className="rounded bg-emerald-500 px-4 py-2 text-sm font-bold text-slate-950">Create order</button>
              </form>
              <div className="mt-3 space-y-2">{S.orders.map((o: any) => (
                <div key={o.id} className="flex flex-wrap items-center gap-3 rounded-xl bg-[#111827] p-3 ring-1 ring-slate-800">
                  <span className="font-mono text-cyan-300">{o.code}</span><span className="min-w-40 flex-1 text-sm">{o.title}</span>
                  <span className="text-xs text-slate-400">triage {(o.triage_score || 0).toFixed(2)} · {o.weight_kg}kg · {o.source}</span>
                  {o.relay_plan?.rendezvous && <span className="rounded bg-violet-500/20 px-2 py-0.5 text-[11px] text-violet-300">relay @ {o.relay_plan.rendezvous} via {o.relay_plan.leg2_vehicle}</span>}
                  <span className={`rounded px-2 py-0.5 text-[11px] ${badge(o.status)}`}>{o.status}</span>
                </div>))}</div>
            </section>
          )}

          {S.section === 'field' && (
            <section className="mx-auto max-w-2xl p-4">
              <h2 className="text-lg font-bold">Field Responder {S.offlineSim || S.blackout ? '· 📴 Dead-Zone Mode' : ''}</h2>
              <div className="mt-3 flex items-center gap-3 rounded-xl bg-[#111827] p-3 ring-1 ring-slate-800">
                <label className="text-sm">Simulate connectivity loss</label>
                <button onClick={() => S.set({ offlineSim: !S.offlineSim })} className={`rounded px-3 py-1.5 text-xs font-bold ${S.offlineSim ? 'bg-red-500 text-white' : 'bg-slate-700'}`}>{S.offlineSim ? 'RESTORE LINK' : 'DROP LINK'}</button>
                <span className="text-xs text-slate-500">{packets.filter((p) => !p.synced).length} packets queued in IndexedDB</span>
              </div>
              <div className="mt-3 space-y-3 rounded-xl bg-[#111827] p-4 ring-1 ring-slate-800">
                <h3 className="text-sm font-bold text-cyan-300">My active missions (cached routes survive offline)</h3>
                {S.vehicles.filter((v: any) => v.status === 'en_route').map((v: any) => (
                  <div key={v.id} className="rounded bg-slate-900 p-3 text-sm ring-1 ring-slate-800"><b>{v.callsign}</b> → {(v.route || []).join(' → ')}
                    <div className="mt-2 flex gap-2"><button onClick={() => queueOrSend('delivery_log', { order_id: v.assigned_order_id, note: 'Delivered via field app' })} className="rounded bg-emerald-500 px-3 py-1.5 text-xs font-bold text-slate-950">✓ Log delivery</button>
                    <button onClick={() => queueOrSend('hazard_report', { hazard_type: 'flood', name: `Flood ahead of ${v.callsign}`, severity: 0.8, flood_depth_m: 0.7, edge_ids: ['FLOOD-EDGE__RV-EAST'] })} className="rounded bg-amber-500 px-3 py-1.5 text-xs font-bold text-slate-950">⚠ Report hazard</button></div></div>
                ))}
                <button onClick={() => queueOrSend('sos', { shelter_id: S.shelters[0]?.id, title: 'Field SOS — need water/medical', weight_kg: 250 })} className="pulse-critical w-full rounded bg-red-600 py-3 font-black text-white">🆘 ONE-TAP SOS</button>
                <div className="space-y-1">{packets.map((p) => <div key={p.id} className={`rounded p-2 font-mono text-[11px] ring-1 ${p.synced ? 'bg-emerald-500/10 text-emerald-300 ring-emerald-500/30' : 'bg-amber-500/10 text-amber-200 ring-amber-500/30'}`}>{p.synced ? '✓ synced' : '⏳ queued'} · {packetPreview(p.kind, p.payload)}<br/><span className="text-slate-500">{p.created_at}</span></div>)}</div>
                <button onClick={syncNow} disabled={S.offlineSim} className="w-full rounded bg-cyan-500 py-2.5 text-sm font-bold text-slate-950 disabled:opacity-40">⇅ Reconnect &amp; Mesh-Sync Queue</button>
              </div>
            </section>
          )}

          {S.section === 'analytics' && (
            <section className="p-4">
              <div className="flex flex-wrap items-center gap-2"><h2 className="text-lg font-bold">Analytics, Alerts &amp; Audit Logs</h2>
                <div className="ml-auto flex gap-2 no-print"><button onClick={() => exportReport('csv')} className="rounded bg-slate-800 px-3 py-1.5 text-xs">⬇ CSV Report</button><button onClick={() => exportReport('json')} className="rounded bg-slate-800 px-3 py-1.5 text-xs">⬇ JSON Report</button><button onClick={() => exportReport('print')} className="rounded bg-slate-800 px-3 py-1.5 text-xs">🖨 Printable Audit</button></div></div>
              {S.analytics && <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-5">
                {[['Orders fulfilled', `${S.analytics.orders_fulfilled}/${S.analytics.orders_total}`], ['Avg response', `${S.analytics.avg_response_min} min`], ['Fleet utilization', `${Math.round((S.analytics.fleet_utilization || 0) * 100)}%`], ['Lives impacted', S.analytics.lives_impacted_delivered], ['Pending', S.analytics.orders_pending]].map(([k, v]) => <div key={k as string} className="rounded-xl bg-[#111827] p-4 ring-1 ring-slate-800"><div className="text-2xl font-black text-cyan-300">{v}</div><div className="text-xs text-slate-500">{k}</div></div>)}
              </div>}
              <div className="mt-4 grid gap-4 lg:grid-cols-2">
                <div className="h-64 rounded-xl bg-[#111827] p-3 ring-1 ring-slate-800"><div className="mb-2 text-xs text-slate-400">Orders by status</div><ResponsiveContainer>
                  <BarChart data={Object.entries(S.analytics?.orders_by_status || {}).map(([k, v]) => ({ name: k, value: v }))}><XAxis dataKey="name" stroke="#94A3B8" fontSize={11} /><YAxis stroke="#94A3B8" /><Tooltip /><Bar dataKey="value" fill="#06B6D4" /></BarChart></ResponsiveContainer></div>
                <div className="h-64 rounded-xl bg-[#111827] p-3 ring-1 ring-slate-800"><div className="mb-2 text-xs text-slate-400">Fleet by status</div><ResponsiveContainer>
                  <PieChart><Pie data={Object.entries(S.analytics?.vehicle_by_status || {}).map(([k, v]) => ({ name: k, value: v }))} dataKey="value" label>
                    {(Object.keys(S.analytics?.vehicle_by_status || {}).map((_, i) => <Cell key={i} fill={['#10B981', '#06B6D4', '#F59E0B', '#EF4444'][i % 4]} />))}</Pie><Tooltip /></PieChart></ResponsiveContainer></div>
              </div>
              <div className="mt-4 rounded-xl bg-[#111827] p-4 ring-1 ring-slate-800">
                <div className="flex gap-2 text-xs">{['all', 'critical', 'warning', 'stockout', 'reroute', 'blocked', 'delivery'].map((f) => <button key={f} onClick={() => setAlertFilter(f)} className={`rounded px-2 py-1 ${alertFilter === f ? 'bg-cyan-500 text-slate-950 font-bold' : 'bg-slate-800'}`}>{f}</button>)}</div>
                <div className="mt-3 space-y-1">{filteredAlerts.slice(0, 20).map((a: any) => <div key={a.id} className="flex gap-2 text-sm"><span className={a.level === 'critical' ? 'text-red-400' : a.level === 'warning' ? 'text-amber-300' : 'text-cyan-300'}>●</span><span><b>{a.title}</b> — {a.body} <span className="text-slate-500">{new Date(a.created_at).toLocaleString()}</span></span></div>)}</div>
              </div>
              <div className="mt-4 space-y-2">{S.audit.slice(0, 40).map((a: any) => <div key={a.id} className="rounded bg-[#111827] p-3 text-xs ring-1 ring-slate-800"><b className="text-cyan-300">{a.agent} · {a.action}</b> <span className="text-slate-500">{new Date(a.created_at).toLocaleString()}</span><p className="mt-1 text-slate-300">{a.justification}</p></div>)}</div>
            </section>
          )}
        </main>

        {/* Chaos bar */}
        <footer className="no-print border-t border-red-900/60 bg-[#160B12] px-3 py-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-black tracking-wider text-red-400">🌪 CHAOS &amp; DISASTER TWIN</span>
            {CHAOS.map((c) => <button key={c.id} disabled={!isAdmin} onClick={() => chaos(c.id)} className={`rounded px-3 py-1.5 text-xs font-bold ${c.id === 'comms_blackout' && S.blackout ? 'bg-red-500 text-white' : 'bg-red-500/15 text-red-200 ring-1 ring-red-500/40 hover:bg-red-500/30'} disabled:opacity-40`}>{c.label}</button>)}
            {!isAdmin && <span className="text-[11px] text-slate-500">admin role required</span>}
            <span className="ml-auto hidden text-[11px] text-slate-500 lg:inline">inject → swarm re-bids · re-routes · re-allocates within seconds (see decision stream)</span>
          </div>
        </footer>
      </div>
    </div>
  );
}
