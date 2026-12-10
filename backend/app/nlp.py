"""AI Natural-Language Field Intake parser: unstructured SMS -> structured triage + hazards."""
import re

ITEM_PATTERNS = [
    (r"insulin", "INS-10"), (r"diabetic", "INS-10"), (r"trauma|bleeding|medical kit|injured", "MED-TRAUMA"),
    (r"drinking water|water", "WTR-20L"), (r"generator|power", "GEN-5K"),
    (r"blanket", "BLK-THERM"), (r"food|mre|rations|meals?", "MRE-24"),
]

def parse_field_message(msg: str) -> dict:
    low = msg.lower()
    people_m = re.search(r"(\d+)\s*(people|persons|patients|trapped|residents|children)", low)
    people = int(people_m.group(1)) if people_m else 100
    depth_m = None
    ft = re.search(r"(\d+(?:\.\d+)?)\s*(ft|feet|foot)", low)
    if ft: depth_m = round(float(ft.group(1)) * 0.3048, 2)
    mtr = re.search(r"(\d+(?:\.\d+)?)\s*m(?!in)", low)
    if mtr and not depth_m: depth_m = float(mtr.group(1))
    sector_m = re.search(r"sector\s*(\d+)", low)
    items: dict[str, int] = {}
    for pat, sku in ITEM_PATTERNS:
        if re.search(pat, low):
            n = re.search(r"(\d+)\s*(?:patients|diabetic patients)?[^.]{0,20}?" + pat, low)
            qty = int(n.group(1)) if n else (12 if sku == "INS-10" else 20 if sku == "WTR-20L" else max(5, people // 10))
            items[sku] = items.get(sku, 0) + qty
    if not items: items = {"WTR-20L": 20, "MRE-24": max(10, people // 5)}
    criticality = 0.9 if re.search(r"diabetic|insulin|trapped|critical|bleeding|dying", low) else 0.5
    hazards = []
    if "bridge" in low and re.search(r"gone|collapse|broken|down|destroyed", low):
        hazards.append({"type": "bridge_collapse", "name": "North Bridge (NLP-reported)", "severity": 1.0, "flood_depth_m": 0.0, "edge_ids": ["BR-NORTH__W-NORTH", "BR-NORTH__J-NE"], "polygon": [[28.69,77.22],[28.73,77.22],[28.73,77.26],[28.69,77.26]]})
    elif depth_m and depth_m > 0.2:
        hazards.append({"type": "flood", "name": f"Flood {depth_m}m (NLP-reported Sector {sector_m.group(1) if sector_m else '?'})", "severity": min(1.0, depth_m), "flood_depth_m": depth_m, "edge_ids": ["FLOOD-EDGE__W-CENTRAL", "FLOOD-EDGE__RV-EAST"], "polygon": [[28.58,77.21],[28.62,77.23],[28.62,77.26],[28.58,77.27]]})
    if "power" in low or "electric" in low:
        hazards.append({"type": "power_line", "name": "Downed power lines (NLP-reported)", "severity": 0.6, "flood_depth_m": 0.0, "edge_ids": ["J-C__RV-EAST"], "polygon": [[28.60,77.23],[28.64,77.23],[28.64,77.25],[28.60,77.25]]})
    shelter_hint = None
    if sector_m:
        shelter_hint = f"S-{int(sector_m.group(1))}" if int(sector_m.group(1)) <= 7 else None
        if sector_m.group(1) == "7": shelter_hint = "S-7"
    return {
        "people_affected": people, "flood_depth_m": depth_m, "sector": sector_m.group(1) if sector_m else None,
        "shelter_hint_node": shelter_hint, "items": items, "medical_criticality": criticality,
        "hazards": hazards, "title": f"SOS: Sector {sector_m.group(1) if sector_m else '?'} — {people} people, {', '.join(items.keys())}",
        "weight_kg": 320 if "WTR-20L" in items else 150,
        "sms_packet_preview": f"AEGIS-SOS v1 | ppl={people} depth={depth_m} items={','.join(items)} pri=CRIT | {msg[:80]}",
    }
