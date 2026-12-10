import datetime as dt
from sqlalchemy import String, Integer, Float, Boolean, Text, DateTime, ForeignKey, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base

def now(): return dt.datetime.now(dt.timezone.utc)

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[str] = mapped_column(String(40), default="field_responder")  # admin|operator|field_responder
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)

class Warehouse(Base):
    __tablename__ = "warehouses"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    code: Mapped[str] = mapped_column(String(40), unique=True)
    lat: Mapped[float] = mapped_column(Float); lon: Mapped[float] = mapped_column(Float)
    node_id: Mapped[str] = mapped_column(String(40))
    capacity: Mapped[int] = mapped_column(Integer, default=1000)
    cold_chain: Mapped[bool] = mapped_column(Boolean, default=False)
    inventory: Mapped[list["InventoryItem"]] = relationship(back_populates="warehouse", cascade="all, delete-orphan")

class InventoryItem(Base):
    __tablename__ = "inventory_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    warehouse_id: Mapped[int] = mapped_column(ForeignKey("warehouses.id"))
    warehouse: Mapped[Warehouse] = relationship(back_populates="inventory")
    sku: Mapped[str] = mapped_column(String(40))
    name: Mapped[str] = mapped_column(String(160))
    category: Mapped[str] = mapped_column(String(60))  # water|medical|power|shelter|food
    quantity: Mapped[int] = mapped_column(Integer, default=0)
    unit: Mapped[str] = mapped_column(String(30), default="units")
    expiry: Mapped[str] = mapped_column(String(20), default="")
    requires_cold_chain: Mapped[bool] = mapped_column(Boolean, default=False)
    burn_rate_per_day: Mapped[float] = mapped_column(Float, default=10.0)
    batch: Mapped[str] = mapped_column(String(60), default="")

class Vehicle(Base):
    __tablename__ = "vehicles"
    id: Mapped[int] = mapped_column(primary_key=True)
    callsign: Mapped[str] = mapped_column(String(60), unique=True)
    type: Mapped[str] = mapped_column(String(60))  # heavy_truck|rescue_boat|cargo_drone|ambulance
    lat: Mapped[float] = mapped_column(Float); lon: Mapped[float] = mapped_column(Float)
    node_id: Mapped[str] = mapped_column(String(40))
    speed_kmh: Mapped[float] = mapped_column(Float, default=40)
    fuel_pct: Mapped[float] = mapped_column(Float, default=90)
    payload_capacity_kg: Mapped[int] = mapped_column(Integer, default=1000)
    clearance_m: Mapped[float] = mapped_column(Float, default=0.6)  # max flood depth tolerance
    status: Mapped[str] = mapped_column(String(40), default="idle")  # idle|en_route|loading|delivered|broken|blocked
    assigned_order_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    route: Mapped[list] = mapped_column(JSON, default=list)
    route_index: Mapped[int] = mapped_column(Integer, default=0)

class Shelter(Base):
    __tablename__ = "shelters"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    lat: Mapped[float] = mapped_column(Float); lon: Mapped[float] = mapped_column(Float)
    node_id: Mapped[str] = mapped_column(String(40))
    population: Mapped[int] = mapped_column(Integer, default=100)
    vulnerability: Mapped[float] = mapped_column(Float, default=0.5)
    medical_criticality: Mapped[float] = mapped_column(Float, default=0.5)
    last_resupply_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    needs: Mapped[dict] = mapped_column(JSON, default=dict)

class ReliefOrder(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    shelter_id: Mapped[int] = mapped_column(ForeignKey("shelters.id"))
    title: Mapped[str] = mapped_column(String(200))
    items: Mapped[dict] = mapped_column(JSON, default=dict)
    weight_kg: Mapped[int] = mapped_column(Integer, default=200)
    priority: Mapped[str] = mapped_column(String(30), default="high")
    triage_score: Mapped[float] = mapped_column(Float, default=0.5)
    status: Mapped[str] = mapped_column(String(40), default="pending")  # pending|assigned|en_route|delivered|split
    source: Mapped[str] = mapped_column(String(40), default="manual")  # manual|sms_nlp|simulation
    raw_message: Mapped[str] = mapped_column(Text, default="")
    assigned_vehicle_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    relay_plan: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
    delivered_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class Hazard(Base):
    __tablename__ = "hazards"
    id: Mapped[int] = mapped_column(primary_key=True)
    type: Mapped[str] = mapped_column(String(60))  # flood|landslide|power_line|bridge_collapse
    name: Mapped[str] = mapped_column(String(160))
    severity: Mapped[float] = mapped_column(Float, default=0.7)
    flood_depth_m: Mapped[float] = mapped_column(Float, default=0.0)
    polygon: Mapped[list] = mapped_column(JSON, default=list)  # [[lat,lon],...]
    edge_ids: Mapped[list] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    decay_at: Mapped[dt.datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    agent: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(120))
    trigger: Mapped[str] = mapped_column(Text, default="")
    alternatives: Mapped[list] = mapped_column(JSON, default=list)
    justification: Mapped[str] = mapped_column(Text, default="")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)

class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    level: Mapped[str] = mapped_column(String(30), default="info")  # info|warning|critical
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(60), default="")
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=now)
