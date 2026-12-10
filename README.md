# AEGIS-SWARM — Autonomous Emergency Response & Supply Chain Logistics Platform

Tactical command center where 5 autonomous agents (Weather/Hazard, Inventory/Triage,
Fleet/Telemetry, Hazard-Aware Routing, Swarm Coordinator) run a **Contract Net auction**,
re-route convoys around live hazards, plan multi-modal relay handoffs, and explain every
decision in an immutable audit log.

## Quick start

### Docker (recommended)
```bash
cp .env.example .env
docker compose up --build
```
Frontend http://localhost:3000 · Backend http://localhost:8000/docs

### Local without Docker (SQLite + in-memory bus fallback)
Backend (Python 3.11+):
```bash
cd backend && pip install -r requirements.txt && uvicorn app.main:app --port 8000
```
Frontend (Node 20+):
```bash
cd frontend && npm install && npm run dev
```
Or `./start.ps1` (Windows) / `./start.sh` (bash).

**Seeded logins:** admin@aegis.local/admin123 (Command Admin) · operator@aegis.local/operator123 ·
field@aegis.local/field123

## Try the differentiating features (2 minutes)

1. **Command Map** — click **▶ Run Swarm Auction**: ORD-1001/1002/1003 are bid for by every idle
   vehicle×warehouse pair; winners move on the dark tactical map.
2. **Chaos & Disaster Twin** (bottom bar): *Flash Flood Surge* floods Riverfront edges (1.1m >
   truck clearance) → watch convoys re-route in the decision stream. *Bridge Collapse* closes
   North Bridge. *Vehicle Breakdown* strands a convoy and re-queues its order. *Comms Blackout*
   pauses telemetry (field mode goes offline-first).
3. **NLP Field Intake** (SMS panel on map): try *"Sector 7 school flooded 4ft, 180 people trapped,
   12 diabetic patients need insulin and drinking water, north bridge gone"* → structured triage
   order + bridge-collapse hazard, auto-dispatched.
4. **Field Responder → Drop Link**: log deliveries / report hazards / one-tap SOS offline — packets
   queue in IndexedDB (Dexie) with LoRa/SMS previews, then **Reconnect & Mesh-Sync**.
5. **Analytics & Audit**: KPIs, filterable alerts, CSV/JSON/printable mission audit export.

## Architecture

| Layer | Implementation |
|---|---|
| Frontend | Next.js 15 App Router, TypeScript, Tailwind, Leaflet (CARTO dark tiles, GeoJSON-style hazard polygons), Recharts, Zustand, Dexie/IndexedDB + Service Worker |
| Backend | FastAPI, Pydantic v2, WebSockets (`/ws/telemetry`), JWT RBAC (admin/operator/field_responder), SQLAlchemy (Postgres in Docker, SQLite fallback) |
| Swarm | 5 agents in `backend/app/agents/engine.py`; routing graph with `Edge_Cost = Base_Time*(1+α·Hazard_Risk)+Terrain_Penalty` (Dijkstra, cross-checked via NetworkX), relay planning, Contract Net bidding with alternatives logged |
| Event bus | Redis pub/sub when `REDIS_URL` set (`docker compose --profile full up`), in-memory async fallback otherwise |

Edge routing: flood depth > vehicle clearance, bridge collapse, or terrain mismatch ⇒ infinite cost ⇒
automatic mid-transit re-routing or 2-leg relay (heavy truck → rendezvous → rescue boat/drone).

## Tests

```bash
cd backend && python -m pytest tests -q   # 3 tests: auth/RBAC, NLP parse, chaos+dispatch
```

## API highlights
`POST /api/auth/login` · CRUD `/api/warehouses|inventory|vehicles|shelters|orders|hazards` ·
`POST /api/swarm/dispatch` · `POST /api/nlp/intake` · `POST /api/simulate/chaos` ·
`POST /api/offline/sync` · `GET /api/analytics|audit|alerts|report?fmt=csv|json` · `WS /ws/telemetry`
