from pydantic import BaseModel, Field
from typing import Any

class LoginIn(BaseModel):
    email: str; password: str

class UserIn(BaseModel):
    name: str; email: str; password: str; role: str = "field_responder"

class WarehouseIn(BaseModel):
    name: str; code: str; lat: float; lon: float; node_id: str; capacity: int = 1000; cold_chain: bool = False

class InventoryIn(BaseModel):
    warehouse_id: int; sku: str; name: str; category: str; quantity: int = 0; unit: str = "units"; expiry: str = ""; requires_cold_chain: bool = False; burn_rate_per_day: float = 10; batch: str = ""

class VehicleIn(BaseModel):
    callsign: str; type: str; lat: float; lon: float; node_id: str; speed_kmh: float = 40; fuel_pct: float = 90; payload_capacity_kg: int = 1000; clearance_m: float = 0.6

class ShelterIn(BaseModel):
    name: str; lat: float; lon: float; node_id: str; population: int = 100; vulnerability: float = 0.5; medical_criticality: float = 0.5; needs: dict[str, Any] = {}

class OrderIn(BaseModel):
    shelter_id: int; title: str; items: dict[str, Any] = {}; weight_kg: int = 200; priority: str = "high"

class HazardIn(BaseModel):
    type: str; name: str; severity: float = 0.8; flood_depth_m: float = 0.0; polygon: list = []; edge_ids: list[str] = []; decay_minutes: int = 60

class NLPIn(BaseModel):
    message: str; shelter_id: int | None = None; lat: float | None = None; lon: float | None = None

class ChaosIn(BaseModel):
    scenario: str  # flood_surge|bridge_collapse|sos_spike|breakdown|comms_blackout
    target_id: int | None = None

class DispatchIn(BaseModel):
    order_ids: list[int] = []

class OfflineSyncIn(BaseModel):
    packets: list[dict[str, Any]] = []
