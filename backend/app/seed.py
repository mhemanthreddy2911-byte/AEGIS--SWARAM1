import datetime as dt
from sqlalchemy.orm import Session
from .models import User, Warehouse, InventoryItem, Vehicle, Shelter, ReliefOrder, Hazard, AuditLog
from .security import hash_password
from .graph import NODES
from .config import settings
import random

def seed(db: Session):
    if db.query(User).first():
        return
    db.add_all([
        User(name="Aegis Commander", email=settings.admin_email, password_hash=hash_password("admin123"), role="admin"),
        User(name="Logistics Lead", email="operator@aegis.local", password_hash=hash_password("operator123"), role="operator"),
        User(name="Field Unit 7", email="field@aegis.local", password_hash=hash_password("field123"), role="field_responder"),
    ])
    warehouses = [
        Warehouse(name="North Ridge Depot", code="WH-NORTH", lat=NODES["W-NORTH"][0], lon=NODES["W-NORTH"][1], node_id="W-NORTH", capacity=5000, cold_chain=True),
        Warehouse(name="Central Relief Hub", code="WH-CENTRAL", lat=NODES["W-CENTRAL"][0], lon=NODES["W-CENTRAL"][1], node_id="W-CENTRAL", capacity=8000, cold_chain=True),
        Warehouse(name="South Harbor Depot", code="WH-SOUTH", lat=NODES["W-SOUTH"][0], lon=NODES["W-SOUTH"][1], node_id="W-SOUTH", capacity=4000, cold_chain=False),
    ]
    db.add_all(warehouses); db.flush()
    skus = [
        ("WTR-20L","Clean Water 20L","water",900,60,"units",True),("MED-TRAUMA","Trauma Medical Kit","medical",240,25,"kits",True),
        ("GEN-5K","Generator 5kW","power",38,2,"units",False),("BLK-THERM","Thermal Blanket","shelter",1200,90,"units",False),
        ("MRE-24","MRE Food Pack (24h)","food",2000,180,"packs",False),("INS-10","Insulin Cold Pack","medical",120,18,"packs",True),
    ]
    for wi, wh in enumerate(warehouses):
        for sku,name,cat,qty,burn,unit,cold in skus:
            db.add(InventoryItem(warehouse_id=wh.id, sku=sku, name=name, category=cat, quantity=max(10,int(qty*(0.4+0.3*wi))), unit=unit, expiry="2027-06-30", requires_cold_chain=cold, burn_rate_per_day=burn, batch=f"B-{sku}-01"))
    vehicles = [
        ("HT-01","heavy_truck","W-NORTH",1.0,1000),("HT-02","heavy_truck","W-CENTRAL",0.9,1200),("HT-03","heavy_truck","W-SOUTH",0.9,1000),
        ("RB-01","rescue_boat","RV-EAST",2.0,600),("RB-02","rescue_boat","RV-WEST",2.0,600),
        ("CD-01","cargo_drone","W-CENTRAL",9.9,40),("CD-02","cargo_drone","W-NORTH",9.9,40),
        ("AMB-01","ambulance","HOSP-1",0.5,300),("AMB-02","ambulance","W-SOUTH",0.5,300),
    ]
    for cs,typ,node,clr,cap in vehicles:
        lat,lon = NODES[node]
        db.add(Vehicle(callsign=cs, type=typ, lat=lat, lon=lon, node_id=node, speed_kmh=55 if typ!="cargo_drone" else 70, fuel_pct=random.randint(65,98), payload_capacity_kg=cap, clearance_m=clr, status="idle"))
    shelters = [
        ("Sector 1 School Shelter","S-1",420,0.8,0.6),("East Harbor Shelter","S-2",610,0.7,0.4),
        ("Stadium Relief Camp","S-3",980,0.6,0.3),("Airport Terminal Shelter","S-4",300,0.5,0.5),
        ("West Mill Shelter","S-5",260,0.9,0.7),("South Market Shelter","S-6",540,0.65,0.45),
        ("Sector 7 School Shelter","S-7",180,0.85,0.75),("Central General Hospital","HOSP-1",90,0.4,1.0),
    ]
    for name,node,pop,vuln,med in shelters:
        lat,lon=NODES[node]
        db.add(Shelter(name=name, lat=lat, lon=lon, node_id=node, population=pop, vulnerability=vuln, medical_criticality=med, last_resupply_at=dt.datetime.now(dt.timezone.utc)-dt.timedelta(hours=random.randint(2,30)), needs={"water":pop//10,"food":pop//20}))
    db.flush()
    s7 = db.query(Shelter).filter_by(node_id="S-7").first()
    db.add_all([
        ReliefOrder(code="ORD-1001", shelter_id=s7.id, title="Water + insulin for Sector 7 (180 people)", items={"WTR-20L":40,"INS-10":12}, weight_kg=320, priority="critical", triage_score=0.92, source="sms_nlp", raw_message="Sector 7 school flooded 4ft, 180 people trapped, 12 diabetic patients need insulin and drinking water, north bridge gone"),
        ReliefOrder(code="ORD-1002", shelter_id=db.query(Shelter).filter_by(node_id="S-1").first().id, title="Blankets & MREs — Sector 1", items={"BLK-THERM":200,"MRE-24":400}, weight_kg=500, priority="high", triage_score=0.71),
        ReliefOrder(code="ORD-1003", shelter_id=db.query(Shelter).filter_by(node_id="S-5").first().id, title="Trauma kits — West Mill", items={"MED-TRAUMA":20}, weight_kg=90, priority="high", triage_score=0.68),
    ])
    # Initial flood hazard on Riverfront / Last Bridge edges
    db.add(Hazard(type="flood", name="Riverfront flooding", severity=0.65, flood_depth_m=0.45,
        polygon=[[28.58,77.21],[28.62,77.23],[28.62,77.26],[28.58,77.27]], edge_ids=["FLOOD-EDGE__W-CENTRAL","FLOOD-EDGE__RV-EAST"],
        decay_at=dt.datetime.now(dt.timezone.utc)+dt.timedelta(hours=3)))
    db.add(AuditLog(agent="WeatherAgent", action="INITIAL_HAZARD_INGEST", trigger="Seed simulation start", justification="Flood polygon from Riverfront gauge river_level_rising; edge risk raised on Riverfront Rd and Last Bridge Rd.", alternatives=[{"option":"No hazard","rejected":"Gauge +0.45m above truck clearance threshold for standard trucks"}]))
    db.commit()
