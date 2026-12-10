'use client';
import { useEffect, useRef } from 'react';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';

const VEHICLE_STYLE: Record<string, { color: string; label: string }> = {
  heavy_truck: { color: '#10B981', label: '🚛' }, rescue_boat: { color: '#06B6D4', label: '🛥' },
  cargo_drone: { color: '#A78BFA', label: '🛸' }, ambulance: { color: '#F59E0B', label: '🚑' },
};

export default function MapView({ vehicles, warehouses, shelters, hazards, graph }: any) {
  const ref = useRef<HTMLDivElement>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerRef = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!ref.current || mapRef.current) return;
    const map = L.map(ref.current, { center: [28.62, 77.22], zoom: 11, zoomControl: false });
    L.control.zoom({ position: 'bottomright' }).addTo(map);
    L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', { attribution: '© OpenStreetMap © CARTO', maxZoom: 19 }).addTo(map);
    layerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;
    return () => { map.remove(); mapRef.current = null; };
  }, []);

  useEffect(() => {
    const map = mapRef.current, layer = layerRef.current;
    if (!map || !layer) return;
    layer.clearLayers();
    // road graph
    if (graph?.edges) for (const e of graph.edges) {
      const a = graph.nodes[e.a], b = graph.nodes[e.b]; if (!a || !b) continue;
      const blocked = e.closed || e.hazard_risk > 0.5;
      L.polyline([[a.lat, a.lon], [b.lat, b.lon]] as any, { color: blocked ? '#EF4444' : e.hazard_risk > 0.15 ? '#F59E0B' : '#334155', weight: blocked ? 4 : 2, dashArray: blocked ? '2 6' : undefined, opacity: 0.85 })
        .bindTooltip(`${e.name} — risk ${(e.hazard_risk || 0).toFixed(2)} · flood ${e.flood_depth_m}m${e.closed ? ' · CLOSED' : ''}`).addTo(layer);
    }
    // active vehicle routes
    for (const v of vehicles || []) {
      if (v.route?.length) L.polyline([[v.lat, v.lon], ...v.route.map((n: string) => graph?.nodes?.[n] ? [graph.nodes[n].lat, graph.nodes[n].lon] : [v.lat, v.lon])] as any, { color: '#06B6D4', weight: 3, dashArray: '6 5' }).addTo(layer);
    }
    // hazards
    for (const h of hazards || []) {
      if (!h.active || !h.polygon?.length) continue;
      const color = h.type === 'bridge_collapse' ? '#EF4444' : h.type === 'flood' ? '#EF4444' : '#F59E0B';
      L.polygon(h.polygon, { color, fillColor: color, fillOpacity: 0.22, weight: 2 }).bindTooltip(`${h.name}<br/>severity ${h.severity} · flood ${h.flood_depth_m}m`).addTo(layer);
    }
    // warehouses
    for (const w of warehouses || []) {
      const stock = w.inventory?.reduce((s: number, i: any) => s + i.quantity, 0) || 0;
      L.circleMarker([w.lat, w.lon], { radius: 10, color: '#10B981', fillColor: '#064E3B', fillOpacity: 0.95, weight: 2 })
        .bindPopup(`<b>${w.code}</b> ${w.name}<br/>Stock units: ${stock}${w.cold_chain ? '<br/>❄ Cold chain' : ''}`).addTo(layer);
    }
    // shelters
    for (const s of shelters || []) {
      const crit = (s.triage_score || 0) > 0.7;
      L.circleMarker([s.lat, s.lon], { radius: crit ? 9 : 7, color: crit ? '#EF4444' : '#F59E0B', fillOpacity: 0.5, weight: 2 })
        .bindPopup(`<b>${s.name}</b><br/>Pop ${s.population} · triage ${(s.triage_score || 0).toFixed(2)}`).addTo(layer);
    }
    // vehicles (divIcon => crisp emoji markers that move with telemetry)
    for (const v of vehicles || []) {
      const st = VEHICLE_STYLE[v.type] || { color: '#E5E7EB', label: '•' };
      const icon = L.divIcon({ className: '', html: `<div style="background:${v.status === 'broken' ? '#EF4444' : st.color};color:#0B0F19;border-radius:9999px;width:26px;height:26px;display:flex;align-items:center;justify-content:center;font-size:14px;border:2px solid #0B0F19">${st.label}</div>`, iconSize: [26, 26], iconAnchor: [13, 13] });
      L.marker([v.lat, v.lon], { icon }).bindPopup(`<b>${v.callsign}</b> (${v.type})<br/>Status: ${v.status}<br/>Fuel/battery: ${Number(v.fuel_pct).toFixed(0)}%<br/>Clearance: ${v.clearance_m}m<br/>Node: ${v.node_id}`).addTo(layer);
    }
  }, [vehicles, warehouses, shelters, hazards, graph]);

  return <div ref={ref} className="h-full w-full" style={{ minHeight: 320 }} />;
}
