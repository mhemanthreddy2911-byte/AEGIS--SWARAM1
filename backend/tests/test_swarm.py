import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["DATABASE_URL"] = "sqlite:///./test_aegis.db"
from fastapi.testclient import TestClient
from app.main import app

c = TestClient(app)

def test_health_and_auth():
    assert c.get("/api/health").json()["status"] == "ok"
    r = c.post("/api/auth/login", json={"email": "admin@aegis.local", "password": "admin123"})
    assert r.status_code == 200, r.text
    tok = r.json()["access_token"]; h = {"Authorization": f"Bearer {tok}"}
    assert c.get("/api/warehouses").status_code in (200, 401)
    assert len(c.get("/api/vehicles", headers=h).json()) >= 9
    assert len(c.get("/api/shelters", headers=h).json()) >= 8
    assert len(c.get("/api/graph").json()["edges"]) >= 20

def test_nlp_and_dispatch():
    tok = c.post("/api/auth/login", json={"email": "admin@aegis.local", "password": "admin123"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    r = c.post("/api/nlp/intake", headers=h, json={"message": "Sector 7 school flooded 4ft, 180 people trapped, 12 diabetic patients need insulin and drinking water, north bridge gone"})
    assert r.status_code == 200, r.text
    p = r.json()["parsed"]
    assert p["people_affected"] == 180 and p["flood_depth_m"] == 1.22
    assert "INS-10" in p["items"] and any(hz["type"] == "bridge_collapse" for hz in p["hazards"])
    d = c.post("/api/simulate/chaos", headers=h, json={"scenario": "flood_surge"})
    assert d.status_code == 200 and "Flood" in d.json()["detail"]
    a = c.get("/api/analytics", headers=h); assert a.status_code == 200 and a.json()["orders_total"] >= 3
    rep = c.get("/api/report?fmt=json", headers=h); assert rep.status_code == 200
    assert any(x["agent"] for x in c.get("/api/audit", headers=h).json())

def test_rbac():
    tok = c.post("/api/auth/login", json={"email": "field@aegis.local", "password": "field123"}).json()["access_token"]
    r = c.post("/api/simulate/chaos", headers={"Authorization": f"Bearer {tok}"}, json={"scenario": "flood_surge"})
    assert r.status_code == 403
