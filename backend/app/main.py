import asyncio, csv, datetime as dt, io, json, random
from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect, Query, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, JSONResponse
from sqlalchemy.orm import Session
from .config import settings
from .db import Base, engine, SessionLocal, get_db, bus
from .models import User, Warehouse, InventoryItem, Vehicle, Shelter, ReliefOrder, Hazard, AuditLog, Alert
from .schemas import *
from .security import hash_password, verify_password, create_token, decode_token
from .seed import seed
from .graph import graph, NODES
from .nlp import parse_field_message
from .agents.engine import weather_agent, inventory_agent, fleet_agent, coordinator, log, alert as mk_alert

Base.metadata.create_all(bind=engine)
# re-apply seed hazards to graph on boot
with SessionLocal() as _db:
    seed(_db)
    for hz in _db.query(Hazard).filter_by(active=True).all(): weather_agent.apply_hazard_to_graph(hz)

app = FastAPI(title="AEGIS-SWARM", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins + ["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

state = {"comms_blackout": False, "weather": None, "tick": 0}

# ---------- auth ----------
async def current_user(authorization: str | None = Header(default=None, alias="Authorization")) -> dict:
    if not authorization or not authorization.startswith("Bearer "): raise HTTPException(401, "Missing token")
    payload = decode_token(authorization[7:])
    if not payload: raise HTTPException(401, "Invalid/expired token")
    return payload

def require_roles(*roles):
    async def dep(user: dict = Depends(current_user)):
        if user["role"] not in roles: raise HTTPException(403, f"Requires role {roles}")
        return user
    return dep

def ser(obj, fields):
    return {f: getattr(obj, f) for f in fields}

@app.post("/api/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.query(User).filter_by(email=body.email).first()
    if not u or not verify_password(body.password, u.password_hash): raise HTTPException(401, "Bad credentials")
    tok = create_token(u.id, u.email, u.role)
    return {"access_token": tok, "user": {"id": u.id, "name": u.name, "email": u.email, "role": u.role}}

@app.get("/api/auth/me")
async def me(user: dict = Depends(current_user)): return user

@app.get("/api/users")
def list_users(db: Session = Depends(get_db), user: dict = Depends(current_user)):
    return [{"id":u.id,"name":u.name,"email":u.email,"role":u.role} for u in db.query(User).all()]

@app.post("/api/users", status_code=201)
def create_user(body: UserIn, db: Session = Depends(get_db), user: dict = Depends(require_roles("admin"))):
    if db.query(User).filter_by(email=body.email).first(): raise HTTPException(409, "Email exists")
    u = User(name=body.name, email=body.email, password_hash=hash_password(body.password), role=body.role)
    db.add(u); db.commit(); db.refresh(u); return {"id":u.id,"email":u.email,"role":u.role}

# ---------- generic CRUD helper ----------
def crud_list(model, fields, db, filters=None):
    q = db.query(model)
    if filters:
        for k,v in filters.items():
            if v is not None: q = q.filter(getattr(model,k)==v)
    return [ser(r, fields) for r in q.all()]

@app.get("/api/warehouses")
def warehouses(db: Session = Depends(get_db)):
    out=[]
    for w in db.query(Warehouse).all():
        d=ser(w,["id","name","code","lat","lon","node_id","capacity","cold_chain"]); d["inventory"]=[ser(i,["id","sku","name","category","quantity","unit","expiry","requires_cold_chain","burn_rate_per_day","batch"]) for i in w.inventory]; out.append(d)
    return out

@app.post("/api/warehouses", status_code=201)
def create_warehouse(b: WarehouseIn, db: Session = Depends(get_db), user: dict = Depends(require_roles("admin","operator"))):
    w=Warehouse(**b.model_dump()); db.add(w); db.commit(); db.refresh(w); return ser(w,["id","name","code","lat","lon","node_id","capacity","cold_chain"])

@app.delete("/api/warehouses/{wid}")
def del_warehouse(wid:int, db: Session = Depends(get_db), user: dict = Depends(require_roles("admin"))):
    w=db.get(Warehouse,wid)
    if not w: raise HTTPException(404,"not found")
    db.delete(w); db.commit(); return {"ok":True}

@app.post("/api/inventory", status_code=201)
def create_inv(b: InventoryIn, db: Session = Depends(get_db), user: dict = Depends(require_roles("admin","operator"))):
    i=InventoryItem(**b.model_dump()); db.add(i); db.commit(); db.refresh(i); return ser(i,["id","warehouse_id","sku","name","category","quantity","unit","expiry","requires_cold_chain","burn_rate_per_day","batch"])

@app.patch("/api/inventory/{iid}")
def patch_inv(iid:int, quantity:int|None=None, db: Session = Depends(get_db), user: dict = Depends(require_roles("admin","operator"))):
    i=db.get(InventoryItem,iid)
    if not i: raise HTTPException(404,"not found")
    if quantity is not None: i.quantity=max(0,quantity)
    db.commit(); return {"id":i.id,"quantity":i.quantity}

@app.get("/api/vehicles")
def vehicles(db: Session = Depends(get_db)):
    return [ser(v,["id","callsign","type","lat","lon","node_id","speed_kmh","fuel_pct","payload_capacity_kg","clearance_m","status","assigned_order_id","route","route_index"]) for v in db.query(Vehicle).all()]

@app.post("/api/vehicles", status_code=201)
def create_vehicle(b: VehicleIn, db: Session = Depends(get_db), user: dict = Depends(require_roles("admin","operator"))):
    v=Vehicle(**b.model_dump()); db.add(v); db.commit(); db.refresh(v); return ser(v,["id","callsign","type","lat","lon","node_id","speed_kmh","fuel_pct","payload_capacity_kg","clearance_m","status"])

@app.get("/api/shelters")
def shelters(db: Session = Depends(get_db)):
    out=[]
    for s in db.query(Shelter).all():
        d=ser(s,["id","name","lat","lon","node_id","population","vulnerability","medical_criticality","needs"]); d["triage_score"]=inventory_agent.triage_score(s); d["last_resupply_at"]=s.last_resupply_at.isoformat() if s.last_resupply_at else None; out.append(d)
    return out

@app.post("/api/shelters", status_code=201)
def create_shelter(b: ShelterIn, db: Session = Depends(get_db), user: dict = Depends(require_roles("admin","operator"))):
    s=Shelter(**b.model_dump()); db.add(s); db.commit(); db.refresh(s); return ser(s,["id","name","lat","lon","node_id","population"])

@app.get("/api/orders")
def orders(db: Session = Depends(get_db), status: str|None=None):
    q=db.query(ReliefOrder)
    if status: q=q.filter_by(status=status)
    return [ser(o,["id","code","shelter_id","title","items","weight_kg","priority","triage_score","status","source","raw_message","assigned_vehicle_id","relay_plan"]) | {"created_at": o.created_at.isoformat() if o.created_at else None} for o in q.order_by(ReliefOrder.triage_score.desc()).all()]

@app.post("/api/orders", status_code=201)
def create_order(b: OrderIn, db: Session = Depends(get_db), user: dict = Depends(current_user)):
    s=db.get(Shelter,b.shelter_id)
    if not s: raise HTTPException(404,"shelter not found")
    code=f"ORD-{1000+ (db.query(ReliefOrder).count()+1)}"
    o=ReliefOrder(code=code, shelter_id=s.id, title=b.title, items=b.items, weight_kg=b.weight_kg, priority=b.priority, triage_score=inventory_agent.triage_score(s), source="manual")
    db.add(o); db.commit(); db.refresh(o); return ser(o,["id","code","title","triage_score","status"])

@app.get("/api/hazards")
def hazards(db: Session = Depends(get_db)):
    return [ser(h,["id","type","name","severity","flood_depth_m","polygon","edge_ids","active"]) for h in db.query(Hazard).all()]

@app.post("/api/hazards", status_code=201)
async def create_hazard(b: HazardIn, db: Session = Depends(get_db), user: dict = Depends(require_roles("admin","operator","field_responder"))):
    hz=Hazard(type=b.type,name=b.name,severity=b.severity,flood_depth_m=b.flood_depth_m,polygon=b.polygon,edge_ids=b.edge_ids, decay_at=dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=b.decay_minutes))
    db.add(hz); db.flush(); weather_agent.apply_hazard_to_graph(hz)
    log(db,"WeatherAgent","HAZARD_CREATED",f"Manual hazard {b.name}",f"{b.type} severity {b.severity} applied to edges {b.edge_ids}; flood {b.flood_depth_m}m. Affected vehicles will be re-routed by Coordinator.",payload={"hazard":b.name})
    db.commit(); db.refresh(hz)
    actions=coordinator.reroute_blocked(db)
    await bus.publish({"type":"hazard","hazard":ser(hz,["id","type","name","severity","flood_depth_m","polygon","edge_ids"]), "rerouted":actions})
    return ser(hz,["id","type","name","severity","flood_depth_m","polygon","edge_ids"])

@app.get("/api/graph")
def get_graph(): return {"nodes":{k:{"lat":v[0],"lon":v[1]} for k,v in graph.nodes.items()}, "edges":list(graph.edges.values())}

@app.get("/api/audit")
def audit(db: Session = Depends(get_db), limit:int=Query(100,le=500)):
    return [{"id":a.id,"agent":a.agent,"action":a.action,"trigger":a.trigger,"justification":a.justification,"alternatives":a.alternatives,"payload":a.payload,"created_at":a.created_at.isoformat()} for a in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(limit).all()]

@app.get("/api/alerts")
def alerts(db: Session = Depends(get_db)):
    return [{"id":a.id,"level":a.level,"title":a.title,"body":a.body,"kind":a.kind,"read":a.read,"created_at":a.created_at.isoformat()} for a in db.query(Alert).order_by(Alert.id.desc()).limit(100).all()]

@app.post("/api/alerts/{aid}/read")
def read_alert(aid:int, db: Session = Depends(get_db), user: dict = Depends(current_user)):
    a=db.get(Alert,aid)
    if a: a.read=True; db.commit()
    return {"ok":True}

@app.get("/api/analytics")
def analytics(db: Session = Depends(get_db)):
    orders=db.query(ReliefOrder).all(); vehicles=db.query(Vehicle).all()
    fulfilled=sum(1 for o in orders if o.status=="delivered")
    resp=[]
    for o in orders:
        if o.delivered_at and o.created_at: resp.append((o.delivered_at.replace(tzinfo=dt.timezone.utc)-o.created_at.replace(tzinfo=dt.timezone.utc)).total_seconds()/60)
    lives=sum(db.get(Shelter,o.shelter_id).population for o in orders if o.status=="delivered" and db.get(Shelter,o.shelter_id))
    return {"orders_total":len(orders),"orders_fulfilled":fulfilled,"orders_pending":sum(1 for o in orders if o.status=="pending"),"avg_response_min":round(sum(resp)/len(resp),1) if resp else 0,
      "fleet_utilization":round(sum(1 for v in vehicles if v.status=="en_route")/max(1,len(vehicles)),3),"fleet_total":len(vehicles),
      "lives_impacted_delivered":lives,"stock_predictive":inventory_agent.predictive(db),
      "orders_by_status":{s:sum(1 for o in orders if o.status==s) for s in ["pending","assigned","en_route","delivered"]},
      "vehicle_by_status":{s:sum(1 for v in vehicles if v.status==s) for s in set(v.status for v in vehicles)}}

@app.get("/api/report")
def report(fmt:str="json", db: Session = Depends(get_db), user: dict = Depends(current_user)):
    rows=[{"order":o.code,"title":o.title,"status":o.status,"triage":o.triage_score,"weight_kg":o.weight_kg,"source":o.source,"created_at":o.created_at.isoformat() if o.created_at else ""} for o in db.query(ReliefOrder).all()]
    audits=[{"agent":a.agent,"action":a.action,"justification":a.justification} for a in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(200).all()]
    if fmt=="csv":
        out=io.StringIO(); w=csv.DictWriter(out,fieldnames=list(rows[0].keys()) if rows else ["order"]); w.writeheader(); w.writerows(rows); return PlainTextResponse(out.getvalue(),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=aegis-mission-report.csv"})
    return {"orders":rows,"audit":audits,"generated_at":dt.datetime.now(dt.timezone.utc).isoformat(),"analytics":analytics(db)}

# ---------- swarm operations ----------
@app.post("/api/swarm/dispatch")
async def dispatch(body: DispatchIn, db: Session = Depends(get_db), user: dict = Depends(require_roles("admin","operator"))):
    res=coordinator.dispatch(db, body.order_ids or None)
    await bus.publish({"type":"dispatch","results":res}); return {"dispatched":res}

@app.post("/api/swarm/weather")
async def weather(db: Session = Depends(get_db), user: dict = Depends(current_user)):
    w=await weather_agent.ingest(db); state["weather"]=w; return w

@app.post("/api/nlp/intake")
async def nlp_intake(body: NLPIn, db: Session = Depends(get_db), user: dict = Depends(current_user)):
    parsed=parse_field_message(body.message)
    # resolve shelter
    shelter=None
    if body.shelter_id: shelter=db.get(Shelter,body.shelter_id)
    elif parsed["shelter_hint_node"]: shelter=db.query(Shelter).filter_by(node_id=parsed["shelter_hint_node"]).first()
    if not shelter: shelter=db.query(Shelter).filter(Shelter.name.ilike("%hospital%")).first() or db.query(Shelter).first()
    code=f"ORD-{1000+(db.query(ReliefOrder).count()+1)}"
    # bump criticality/population from parsed
    shelter.medical_criticality=max(shelter.medical_criticality, parsed["medical_criticality"])
    o=ReliefOrder(code=code,shelter_id=shelter.id,title=parsed["title"],items=parsed["items"],weight_kg=parsed["weight_kg"],priority="critical" if parsed["medical_criticality"]>=0.9 else "high",triage_score=inventory_agent.triage_score(shelter),source="sms_nlp",raw_message=body.message)
    db.add(o); db.flush()
    new_hazards=[]
    for h in parsed["hazards"]:
        hz=Hazard(type=h["type"],name=h["name"],severity=h["severity"],flood_depth_m=h["flood_depth_m"],polygon=h["polygon"],edge_ids=h["edge_ids"],decay_at=dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=2))
        db.add(hz); db.flush(); weather_agent.apply_hazard_to_graph(hz); new_hazards.append(h["name"])
    log(db,"NLPIngestionAgent","SMS_PARSED",body.message[:200],f"Parsed {parsed['people_affected']} people, items {parsed['items']}, depth {parsed['flood_depth_m']}m → order {code} for {shelter.name}; new hazards: {new_hazards or 'none'}.",payload=parsed)
    db.commit()
    res=coordinator.dispatch(db,[o.id])
    await bus.publish({"type":"nlp_order","parsed":parsed,"order":code,"dispatched":res})
    return {"parsed":parsed,"order_id":o.id,"code":code,"shelter":shelter.name,"dispatched":res}

@app.post("/api/simulate/chaos")
async def chaos(body: ChaosIn, db: Session = Depends(get_db), user: dict = Depends(require_roles("admin"))):
    s=body.scenario; detail=""
    if s=="flood_surge":
        hz=Hazard(type="flood",name="Flash Flood Surge — Riverfront",severity=0.95,flood_depth_m=1.1,polygon=[[28.57,77.20],[28.63,77.22],[28.63,77.28],[28.57,77.28]],edge_ids=["FLOOD-EDGE__W-CENTRAL","FLOOD-EDGE__RV-EAST","J-C__RV-EAST"],decay_at=dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=2))
        db.add(hz); db.flush(); weather_agent.apply_hazard_to_graph(hz); detail="Flood 1.1m on Riverfront/Last Bridge/East Canal edges. Standard trucks impassable."
        log(db,"ChaosSimulator","FLOOD_SURGE","Commander injected Flash Flood Surge",detail+" Coordinator will re-route/re-bid affected convoys.",payload={})
    elif s=="bridge_collapse":
        hz=Hazard(type="bridge_collapse",name="North Bridge Collapse",severity=1.0,flood_depth_m=0,polygon=[[28.69,77.22],[28.73,77.22],[28.73,77.26],[28.69,77.26]],edge_ids=["BR-NORTH__W-NORTH","BR-NORTH__J-NE"],decay_at=dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=6))
        db.add(hz); db.flush(); weather_agent.apply_hazard_to_graph(hz); detail="North Bridge closed (infinite cost). Traffic forced to Northern Bypass."
        log(db,"ChaosSimulator","BRIDGE_COLLAPSE","Commander injected Bridge Collapse",detail,payload={})
    elif s=="sos_spike":
        created=[]
        for sh in db.query(Shelter).order_by(Shelter.population.desc()).limit(3).all():
            code=f"ORD-{1000+(db.query(ReliefOrder).count()+1)}"
            db.add(ReliefOrder(code=code,shelter_id=sh.id,title=f"SOS Spike — {sh.name} urgent resupply",items={"WTR-20L":60,"MRE-24":100,"MED-TRAUMA":10},weight_kg=450,priority="critical",triage_score=inventory_agent.triage_score(sh),source="simulation"))
            created.append(code)
        detail=f"3 urgent SOS orders created: {created}"; log(db,"ChaosSimulator","SOS_SPIKE","Commander injected Mass SOS Spike",detail,payload={})
    elif s=="breakdown":
        v=db.get(Vehicle,body.target_id) if body.target_id else db.query(Vehicle).filter_by(status="en_route").first() or db.query(Vehicle).first()
        if v: v.status="broken"; v.route=[]; detail=f"{v.callsign} mechanical breakdown at {v.node_id}."
        log(db,"ChaosSimulator","BREAKDOWN","Commander injected Vehicle Breakdown",detail,payload={"vehicle":v.callsign if v else None})
        mk_alert(db,"critical",f"Breakdown: {v.callsign if v else ''}",detail,"breakdown")
        # handoff: re-dispatch its order to another vehicle
        if v and v.assigned_order_id:
            o=db.get(ReliefOrder,v.assigned_order_id)
            if o and o.status!="delivered": o.status="pending"; o.assigned_vehicle_id=None; v.assigned_order_id=None
    elif s=="comms_blackout":
        state["comms_blackout"]=not state["comms_blackout"]; detail=f"Comms blackout {'ON — WS telemetry paused, field mode offline-first' if state['comms_blackout'] else 'OFF — comms restored'}"
        log(db,"ChaosSimulator","COMMS_BLACKOUT","Commander toggled Comms Blackout",detail,payload={})
    else: raise HTTPException(400,f"Unknown scenario {s}")
    db.commit()
    rerouted=coordinator.reroute_blocked(db)
    dispatched=coordinator.dispatch(db) if s in ("sos_spike","breakdown") else []
    await bus.publish({"type":"chaos","scenario":s,"detail":detail,"rerouted":rerouted,"dispatched":dispatched,"blackout":state["comms_blackout"]})
    return {"scenario":s,"detail":detail,"rerouted":rerouted,"dispatched":dispatched,"blackout":state["comms_blackout"]}

@app.post("/api/offline/sync")
async def offline_sync(body: OfflineSyncIn, db: Session = Depends(get_db), user: dict = Depends(current_user)):
    applied=[]
    for pkt in body.packets:
        kind=pkt.get("kind")
        if kind=="delivery_log" and pkt.get("order_id"):
            o=db.get(ReliefOrder,pkt["order_id"])
            if o and o.status!="delivered": o.status="delivered"; o.delivered_at=dt.datetime.now(dt.timezone.utc); applied.append(f"delivered {o.code}")
        elif kind=="hazard_report":
            hz=Hazard(type=pkt.get("hazard_type","flood"),name=pkt.get("name","Field-reported hazard"),severity=float(pkt.get("severity",0.7)),flood_depth_m=float(pkt.get("flood_depth_m",0.5)),polygon=pkt.get("polygon",[]),edge_ids=pkt.get("edge_ids",[]),decay_at=dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=2))
            db.add(hz); db.flush(); weather_agent.apply_hazard_to_graph(hz); applied.append(f"hazard {hz.name}")
        elif kind=="sos":
            s=db.get(Shelter,pkt.get("shelter_id")) if pkt.get("shelter_id") else db.query(Shelter).first()
            if s:
                code=f"ORD-{1000+(db.query(ReliefOrder).count()+1)}"
                db.add(ReliefOrder(code=code,shelter_id=s.id,title=pkt.get("title","Offline SOS"),items=pkt.get("items",{"WTR-20L":20}),weight_kg=int(pkt.get("weight_kg",200)),priority="high",triage_score=inventory_agent.triage_score(s),source="sms_nlp",raw_message=pkt.get("raw_message","")))
                applied.append(f"sos {code}")
    log(db,"OfflineSyncAgent","MESH_SYNC",f"Reconciled {len(body.packets)} offline packets",f"Applied: {applied}. Dexie queue cleared after ack.",payload={"applied":applied})
    db.commit(); res=coordinator.dispatch(db); return {"applied":applied,"dispatched":res}

@app.get("/api/health")
def health(): return {"status":"ok","comms_blackout":state["comms_blackout"],"weather":state["weather"],"openweather_key_configured": bool(settings.openweather_api_key.strip())}

# ---------- websocket + tick loop ----------
@app.websocket("/ws/telemetry")
async def ws_telemetry(ws: WebSocket):
    await ws.accept()
    import asyncio as _a
    q=_a.Queue(); bus.subscribers.append(q)
    try:
        await ws.send_json({"type":"hello","msg":"AEGIS-SWARM telemetry connected","blackout":state["comms_blackout"]})
        while True:
            try:
                msg=await asyncio.wait_for(q.get(),timeout=3)
                await ws.send_json(msg)
            except asyncio.TimeoutError:
                if not state["comms_blackout"]:
                    db=SessionLocal()
                    try:
                        vehicles=[ser(v,["id","callsign","type","lat","lon","node_id","status","fuel_pct","assigned_order_id","route"]) for v in db.query(Vehicle).all()]
                        audit=[{"agent":a.agent,"action":a.action,"justification":a.justification,"created_at":a.created_at.isoformat()} for a in db.query(AuditLog).order_by(AuditLog.id.desc()).limit(20).all()]
                        await ws.send_json({"type":"telemetry","vehicles":vehicles,"audit":audit})
                    finally: db.close()
    except WebSocketDisconnect: pass
    finally:
        if q in bus.subscribers: bus.subscribers.remove(q)

async def tick_loop():
    while True:
        await asyncio.sleep(4); state["tick"]+=1
        db=SessionLocal()
        try:
            expired=weather_agent.decay(db)
            if expired: log(db,"WeatherAgent","HAZARD_DECAYED",", ".join(expired),"Hazard decay timer expired; edge costs restored.",payload={})
            moved=fleet_agent.tick(db)
            # predictive stockout alerts (throttled to every 5 ticks)
            if state["tick"]%5==0:
                for p in inventory_agent.predictive(db):
                    if p["level"]=="critical": mk_alert(db,"critical",f"Stockout forecast {p['sku']} @ {p['warehouse']}",p["recommendation"],"stockout")
            db.commit()
            coordinator.reroute_blocked(db)
            if not state["comms_blackout"]:
                await bus.publish({"type":"tick","tick":state["tick"],"moved":moved,"expired":expired})
        except Exception as e:
            db.rollback()
        finally: db.close()

@app.on_event("startup")
async def startup(): asyncio.create_task(tick_loop())
