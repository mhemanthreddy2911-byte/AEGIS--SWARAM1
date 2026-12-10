"""AEGIS-SWARM 5-agent engine: Weather, Inventory/Triage, Fleet, Routing, Coordinator (Contract Net)."""
import datetime as dt, math, random, re
from sqlalchemy.orm import Session
from ..models import Warehouse, InventoryItem, Vehicle, Shelter, ReliefOrder, Hazard, AuditLog, Alert
from ..graph import graph, edge_id, NODES

def log(db, agent, action, trigger, justification, alternatives=None, payload=None):
    row = AuditLog(agent=agent, action=action, trigger=trigger, justification=justification, alternatives=alternatives or [], payload=payload or {})
    db.add(row); db.flush(); return row

def alert(db, level, title, body, kind=""):
    a = Alert(level=level, title=title, body=body, kind=kind); db.add(a); db.flush(); return a

# ---------- 1. Weather & Hazard Intelligence ----------
class WeatherAgent:
    name = "WeatherAgent"
    async def ingest(self, db: Session):
        """Weather priority: OpenWeatherMap (API key) -> Open-Meteo (keyless) -> fallback simulator."""
        from ..config import settings
        rain, wind, source, key_status, key_error = None, None, None, "not_configured", None
        lat, lon = 28.62, 77.22
        api_key = (settings.openweather_api_key or "").strip()
        if api_key:
            key_status = "configured"
            try:
                import httpx
                async with httpx.AsyncClient(timeout=6) as c:
                    r = await c.get("https://api.openweathermap.org/data/2.5/weather", params={"lat": lat, "lon": lon, "appid": api_key, "units": "metric"})
                    if r.status_code == 200:
                        d = r.json()
                        rain = float((d.get("rain") or {}).get("1h", 0.0))
                        wind = float((d.get("wind") or {}).get("speed", 0.0)) * 3.6  # m/s -> km/h
                        source = "OpenWeatherMap live (API key)"
                    else:
                        key_status = "invalid_or_rate_limited"; key_error = f"OpenWeatherMap HTTP {r.status_code}"
            except Exception as e:
                key_status = "unreachable"; key_error = str(e)[:120]
        if rain is None:
            try:
                import httpx
                async with httpx.AsyncClient(timeout=4) as c:
                    r = await c.get("https://api.open-meteo.com/v1/forecast", params={"latitude": lat, "longitude": lon, "current": "rain,wind_speed_10m"})
                    if r.status_code == 200:
                        rain = r.json().get("current",{}).get("rain"); wind = r.json().get("current",{}).get("wind_speed_10m")
                        source = "Open-Meteo live (keyless fallback)"
            except Exception:
                pass
        if rain is None:
            source = "fallback simulator (river gauge + synth rain)"
            rain = round(random.uniform(2,18),1); wind = round(random.uniform(18,52),1)
        severity = min(1.0, float(rain)/40 + float(wind or 0)/160)
        return {"rain_mm_hr": rain, "wind_kmh": wind, "severity": round(severity,3), "source": source, "openweather_key_status": key_status, "openweather_key_error": key_error, "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat()}

    def apply_hazard_to_graph(self, hz: Hazard):
        for eid in (hz.edge_ids or []):
            e = graph.edges.get(eid)
            if e and hz.active:
                if hz.type == "bridge_collapse": e["closed"] = True; e["hazard_risk"] = 1.0
                elif hz.type == "flood": e["flood_depth_m"] = max(e["flood_depth_m"], hz.flood_depth_m); e["hazard_risk"] = max(e["hazard_risk"], hz.severity)
                else: e["hazard_risk"] = max(e["hazard_risk"], hz.severity * 0.7)

    def decay(self, db: Session):
        now = dt.datetime.now(dt.timezone.utc); expired = []
        for hz in db.query(Hazard).filter_by(active=True).all():
            if hz.decay_at and hz.decay_at.replace(tzinfo=dt.timezone.utc) < now:
                hz.active = False; expired.append(hz.name)
                for eid in (hz.edge_ids or []):
                    e = graph.edges.get(eid)
                    if e: e["closed"] = False; e["flood_depth_m"] = 0.0; e["hazard_risk"] = 0.0
        return expired

# ---------- 2. Inventory & Triage + Predictive ----------
class InventoryAgent:
    name = "InventoryAgent"
    @staticmethod
    def triage_score(shelter: Shelter, order_created=None) -> float:
        hours = max(0.0, (dt.datetime.now(dt.timezone.utc) - shelter.last_resupply_at.replace(tzinfo=dt.timezone.utc)).total_seconds()/3600)
        time_factor = min(1.0, hours/48)
        pop_factor = min(1.0, shelter.population/1000)
        score = 0.35*pop_factor + 0.30*shelter.medical_criticality + 0.20*shelter.vulnerability + 0.15*time_factor
        return round(min(1.0, score), 3)

    def predictive(self, db: Session):
        """Days-of-stock forecast + pre-positioning recommendations before roads cut off."""
        out = []
        for wh in db.query(Warehouse).all():
            for it in db.query(InventoryItem).filter_by(warehouse_id=wh.id).all():
                burn = max(it.burn_rate_per_day, 0.1)
                days = it.quantity / burn
                if days < 4:
                    # recommend transfer from warehouse with most stock of same sku
                    donors = db.query(InventoryItem).filter(InventoryItem.sku==it.sku, InventoryItem.warehouse_id!=wh.id).order_by(InventoryItem.quantity.desc()).all()
                    rec = f"Pre-position {it.sku} from {donors[0].warehouse.code if donors else '—'} → {wh.code} before corridor closure" if donors else "No donor warehouse — expedite procurement"
                    out.append({"warehouse": wh.code, "sku": it.sku, "quantity": it.quantity, "burn_per_day": burn, "days_of_stock": round(days,1), "level": "critical" if days<1.5 else "warning", "recommendation": rec})
        return out

# ---------- 3. Fleet & Telemetry ----------
class FleetAgent:
    name = "FleetAgent"
    def tick(self, db: Session):
        moved = []
        for v in db.query(Vehicle).all():
            if v.status != "en_route" or not v.route: continue
            idx = v.route_index or 0
            dest_node = v.route[idx] if idx < len(v.route) else v.node_id
            if dest_node == v.node_id:
                v.route_index = idx+1
                if v.route_index >= len(v.route):
                    v.status = "delivered"; v.fuel_pct = max(0, v.fuel_pct-12)
                    o = db.get(ReliefOrder, v.assigned_order_id) if v.assigned_order_id else None
                    if o and o.status in ("en_route","assigned","split"):
                        o.status = "delivered"; o.delivered_at = dt.datetime.now(dt.timezone.utc)
                        sh = db.get(Shelter, o.shelter_id)
                        if sh: sh.last_resupply_at = dt.datetime.now(dt.timezone.utc)
                        log(db, self.name, "DELIVERY_COMPLETE", f"{v.callsign} arrived {o.code}", f"{v.callsign} completed {o.code}; shelter population {sh.population if sh else '?'} marked resupplied, triage clock reset.", payload={"order": o.code})
                        alert(db, "info", f"Delivered: {o.code}", f"{v.callsign} delivered to {sh.name if sh else ''}", "delivery")
                continue
            tlat, tlon = NODES[dest_node]
            step = 0.012  # ~1.3km per tick toward next node
            dlat, dlon = tlat-v.lat, tlon-v.lon; dist = math.hypot(dlat,dlon) or 1e-9
            v.lat += dlat/dist*step; v.lon += dlon/dist*step
            v.fuel_pct = max(0.0, v.fuel_pct - (0.4 if v.type!="cargo_drone" else 1.2))
            if math.hypot(tlat-v.lat, tlon-v.lon) < 0.013:
                v.lat, v.lon = tlat, tlon; v.node_id = dest_node; v.route_index = idx+1
            moved.append(v.callsign)
        return moved

# ---------- 4. Hazard-Aware Safe Routing + Relay ----------
class RoutingAgent:
    name = "RoutingAgent"
    def plan_relay(self, db: Session, order, from_warehouse_node: str):
        """2-leg relay: truck to rendezvous, boat/drone final mile. Tries every rendezvous node."""
        shelter = db.get(Shelter, order.shelter_id)
        best = None
        boats = db.query(Vehicle).filter(Vehicle.type.in_(["rescue_boat","cargo_drone"]), Vehicle.status=="idle").all()
        for rv in ["FLOOD-EDGE","RV-EAST","RV-WEST"]:
            leg1, c1 = graph.route(from_warehouse_node, rv, "heavy_truck", 1.0)
            if not leg1: continue
            for b in boats:
                leg2, c2 = graph.route(rv, shelter.node_id, b.type, b.clearance_m)
                if not leg2: continue
                total = c1+c2
                if best is None or total < best["total_cost"]:
                    best = {"rendezvous": rv, "leg1": leg1, "leg2": leg2, "leg2_vehicle": b.callsign, "leg2_vehicle_id": b.id, "total_cost": round(total,1)}
        return best

# ---------- 5. Swarm Order Coordinator (Contract Net auction) ----------
class CoordinatorAgent:
    name = "CoordinatorAgent"
    def __init__(self): self.routing = RoutingAgent(); self.inv = InventoryAgent()

    def dispatch(self, db: Session, only_ids: list[int] | None = None):
        results = []
        orders = db.query(ReliefOrder).filter(ReliefOrder.status=="pending").order_by(ReliefOrder.triage_score.desc()).all()
        if only_ids: orders = [o for o in orders if o.id in only_ids]
        for order in orders:
            shelter = db.get(Shelter, order.shelter_id)
            order.triage_score = self.inv.triage_score(shelter)
            bids = []
            warehouses = db.query(Warehouse).all()
            # warehouse selection: must hold items (or most), nearest feasible
            for v in db.query(Vehicle).filter(Vehicle.status=="idle").all():
                if v.fuel_pct < 15: continue
                for wh in warehouses:
                    path, cost = graph.route(wh.node_id, shelter.node_id, v.type, v.clearance_m)
                    if path:
                        stock_ok = all(any(i.sku==sku and i.quantity>=qty for i in db.query(InventoryItem).filter_by(warehouse_id=wh.id).all()) for sku,qty in (order.items or {}).items()) if order.items else True
                        score = cost + (0 if stock_ok else 40) + (order.weight_kg - v.payload_capacity_kg)*0.05 if order.weight_kg <= v.payload_capacity_kg else cost+60
                        bids.append({"vehicle": v.callsign, "vehicle_id": v.id, "warehouse": wh.code, "warehouse_node": wh.node_id, "path": path, "cost": round(cost,1), "score": round(score,1), "stock_ok": stock_ok, "type": v.type})
            bids.sort(key=lambda b: b["score"])
            if bids:
                win = bids[0]; v = db.get(Vehicle, win["vehicle_id"]); wh = db.query(Warehouse).filter_by(code=win["warehouse"]).first()
                # deduct stock
                for sku,qty in (order.items or {}).items():
                    it = db.query(InventoryItem).filter_by(warehouse_id=wh.id, sku=sku).first()
                    if it: it.quantity = max(0, it.quantity-int(qty))
                v.status = "en_route"; v.node_id = win["warehouse_node"]; v.lat, v.lon = NODES[win["warehouse_node"]]; v.route = win["path"][1:]; v.route_index = 0; v.assigned_order_id = order.id
                order.status = "assigned"; order.assigned_vehicle_id = v.id
                log(db, self.name, "AUCTION_WIN", f"Order {order.code} triage={order.triage_score}", f"Awarded {order.code} to {v.callsign} ({v.type}) from {wh.code}: lowest hazard-weighted cost {win['cost']} min over {len(bids)} bids. Full order fits single vehicle ({order.weight_kg}kg ≤ {v.payload_capacity_kg}kg).", alternatives=bids[:4], payload={"order": order.code, "winner": win})
                results.append({"order": order.code, "vehicle": v.callsign, "type": "direct", "path": win["path"], "cost": win["cost"]})
            else:
                # No direct feasible vehicle (terrain/capacity) -> relay / split
                wh = warehouses[0]
                for cand in warehouses:
                    relay = self.routing.plan_relay(db, order, cand.node_id)
                    if relay: wh = cand; break
                else: relay = None
                if relay:
                    order.status = "assigned"; order.relay_plan = relay
                    v2 = db.get(Vehicle, relay["leg2_vehicle_id"])
                    log(db, self.name, "RELAY_PLAN", f"No direct route for {order.code} (flood depth > clearance or terrain)", f"Multi-modal relay: heavy truck {wh.code}→{relay['rendezvous']}, then {relay['leg2_vehicle']}→{shelter.node_id}. Synchronized rendezvous at {relay['rendezvous']}.", alternatives=bids[:3], payload={"order": order.code, "relay": relay})
                    # dispatch leg2 vehicle so UI shows movement; leg1 simulated in log
                    if v2: v2.status="en_route"; v2.route=relay["leg2"][1:]; v2.route_index=0; v2.assigned_order_id=order.id; order.assigned_vehicle_id=v2.id; order.status="en_route"
                    results.append({"order": order.code, "vehicle": relay["leg2_vehicle"], "type": "relay", "relay": relay})
                else:
                    alert(db, "critical", f"No feasible route: {order.code}", f"All vehicles blocked or insufficient capacity for {shelter.name}. Manual override required.", "route_blocked")
                    log(db, self.name, "AUCTION_FAILED", f"Order {order.code}", "Zero feasible bids: every edge impassable for available fleet terrain classes. Escalated to commander.", alternatives=bids[:3])
                    results.append({"order": order.code, "vehicle": None, "type": "failed"})
        db.commit()
        return results

    def reroute_blocked(self, db: Session):
        """Mid-transit re-routing when a hazard lands on an active route."""
        actions = []
        for v in db.query(Vehicle).filter_by(status="en_route").all():
            if not v.assigned_order_id: continue
            o = db.get(ReliefOrder, v.assigned_order_id)
            if not o: continue
            shelter = db.get(Shelter, o.shelter_id)
            # check remaining edges passable
            remaining = (v.route or [])[v.route_index or 0:]
            blocked = False; cur = v.node_id
            for nxt in remaining:
                if graph.cost(edge_id(cur,nxt), v.type, v.clearance_m) == float("inf"): blocked = True; break
                cur = nxt
            if blocked:
                path, cost = graph.route(v.node_id, shelter.node_id, v.type, v.clearance_m)
                if path:
                    v.route = path[1:]; v.route_index = 0; v.status = "en_route"
                    log(db, self.name, "MID_ROUTE_REROUTE", f"{v.callsign} route blocked by new hazard", f"{v.callsign} re-routed via {path} (hazard-weighted cost {round(cost,1)} min), avoiding impassable edge. Original ETA discarded.", payload={"vehicle": v.callsign, "path": path})
                    alert(db, "warning", f"Re-routed: {v.callsign}", "Convoy re-routed around hazard zone.", "reroute"); actions.append(v.callsign)
                else:
                    relay = self.routing.plan_relay(db, o, v.node_id)
                    v.status = "blocked"
                    log(db, self.name, "VEHICLE_BLOCKED", f"{v.callsign} stranded, no road route", f"No feasible road route for {v.callsign}. Relay candidate: {relay}. Commander notified; cargo handoff advised.", payload={"vehicle": v.callsign, "relay": relay})
                    alert(db, "critical", f"Blocked: {v.callsign}", "Vehicle blocked — awaiting relay handoff.", "blocked"); actions.append(v.callsign+"(blocked)")
        db.commit(); return actions

weather_agent = WeatherAgent(); inventory_agent = InventoryAgent(); fleet_agent = FleetAgent(); routing_agent = RoutingAgent(); coordinator = CoordinatorAgent()
