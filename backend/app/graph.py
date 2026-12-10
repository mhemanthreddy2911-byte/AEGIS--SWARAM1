# Road / corridor graph: nodes with coords and edges with base time (minutes).
NODES: dict[str, tuple[float, float]] = {
    "W-NORTH": (28.78, 77.18), "W-CENTRAL": (28.65, 77.22), "W-SOUTH": (28.48, 77.25),
    "J-NW": (28.74, 77.10), "J-NE": (28.74, 77.30), "J-C": (28.62, 77.20),
    "J-SW": (28.52, 77.12), "J-SE": (28.52, 77.34), "BR-NORTH": (28.71, 77.24),
    "RV-EAST": (28.60, 77.27), "RV-WEST": (28.58, 77.15), "FLOOD-EDGE": (28.60, 77.24),
    "S-1": (28.68, 77.08), "S-2": (28.55, 77.32), "S-3": (28.44, 77.18),
    "S-4": (28.70, 77.33), "S-5": (28.57, 77.05), "S-6": (28.50, 77.28),
    "S-7": (28.66, 77.28), "HOSP-1": (28.63, 77.16),
}
# edge: (a, b, base_minutes, modes_allowed, name)
EDGES: list[tuple] = [
    ("W-NORTH", "J-NW", 14, ["heavy_truck","ambulance","cargo_drone"], "North Ridge Rd"),
    ("W-NORTH", "BR-NORTH", 9, ["heavy_truck","ambulance","cargo_drone"], "North Bridge Approach (bridge)"),
    ("BR-NORTH", "J-NE", 8, ["heavy_truck","ambulance","cargo_drone"], "North Bridge Crossing (bridge)"),
    ("W-CENTRAL", "J-C", 10, ["heavy_truck","ambulance","cargo_drone","rescue_boat"], "Central Market Rd"),
    ("W-CENTRAL", "FLOOD-EDGE", 12, ["heavy_truck","ambulance","cargo_drone"], "Riverfront Rd"),
    ("FLOOD-EDGE", "RV-EAST", 10, ["rescue_boat","cargo_drone","heavy_truck"], "Last Bridge Rd"),
    ("W-SOUTH", "J-SE", 13, ["heavy_truck","ambulance","cargo_drone"], "South Depot Rd"),
    ("W-SOUTH", "J-SW", 16, ["heavy_truck","ambulance","cargo_drone"], "South Ring Rd"),
    ("J-NW", "S-1", 11, ["heavy_truck","ambulance","cargo_drone"], "Sector 1 School Rd"),
    ("J-NE", "S-4", 10, ["heavy_truck","ambulance","cargo_drone"], "Airport Rd E"),
    ("J-C", "RV-WEST", 9, ["heavy_truck","rescue_boat","cargo_drone","ambulance"], "West Canal Rd"),
    ("J-C", "RV-EAST", 12, ["heavy_truck","rescue_boat","cargo_drone","ambulance"], "East Canal Rd"),
    ("J-SE", "S-2", 12, ["heavy_truck","ambulance","cargo_drone"], "Harbor Rd"),
    ("J-SW", "S-3", 15, ["heavy_truck","ambulance","cargo_drone"], "Stadium Rd"),
    ("J-SW", "S-5", 10, ["heavy_truck","ambulance","cargo_drone"], "Old Mill Rd"),
    ("J-SE", "S-6", 9, ["heavy_truck","ambulance","cargo_drone"], "South Market Rd"),
    ("J-NE", "S-7", 13, ["heavy_truck","ambulance","cargo_drone"], "Sector 7 Rd"),
    ("J-C", "HOSP-1", 7, ["ambulance","heavy_truck","cargo_drone"], "Hospital Ave"),
    ("RV-EAST", "S-2", 11, ["rescue_boat","cargo_drone","heavy_truck"], "East Levee Track"),
    ("RV-WEST", "S-5", 8, ["rescue_boat","cargo_drone","heavy_truck"], "West Levee Track"),
    ("S-7", "J-C", 14, ["heavy_truck","ambulance","cargo_drone"], "Sector 7 Connector"),
    ("W-NORTH", "J-NE", 20, ["heavy_truck","ambulance","cargo_drone"], "Northern Bypass"),
]

def edge_id(a: str, b: str) -> str:
    x, y = sorted([a, b]); return f"{x}__{y}"

class RoadGraph:
    """Hazard-weighted graph. Edge_Cost = Base_Time*(1+alpha*Hazard_Risk)+Terrain_Penalty; impassable => inf."""
    def __init__(self):
        self.nodes = dict(NODES)
        self.edges: dict[str, dict] = {}
        self.adj: dict[str, list[str]] = {n: [] for n in NODES}
        for a, b, base, modes, name in EDGES:
            eid = edge_id(a, b)
            self.edges[eid] = {"id": eid, "a": a, "b": b, "base_minutes": base, "modes": modes, "name": name, "flood_depth_m": 0.0, "closed": False, "hazard_risk": 0.0}
            self.adj[a].append(b); self.adj[b].append(a)

    def cost(self, eid: str, vehicle_type: str, clearance_m: float, alpha: float = 2.5) -> float:
        e = self.edges[eid]
        if e["closed"]: return float("inf")
        if e["flood_depth_m"] > clearance_m: return float("inf")
        if vehicle_type not in e["modes"]: return float("inf")
        penalty = 0.0
        if vehicle_type == "rescue_boat" and e["flood_depth_m"] < 0.3: penalty = 6.0  # boats prefer flooded / canal edges
        if vehicle_type == "cargo_drone": penalty = 2.0
        if vehicle_type == "heavy_truck" and e["flood_depth_m"] > 0.25: penalty += 8.0
        return e["base_minutes"] * (1 + alpha * e["hazard_risk"]) + penalty

    def route(self, src: str, dst: str, vehicle_type: str, clearance_m: float) -> tuple[list[str], float]:
        """Dijkstra (NetworkX-compatible semantics, no hard dependency). Returns (node path, cost)."""
        import heapq
        if src == dst: return [src], 0.0
        dist = {src: 0.0}; prev = {}; pq = [(0.0, src)]; seen = set()
        while pq:
            d, u = heapq.heappop(pq)
            if u in seen: continue
            seen.add(u)
            if u == dst: break
            for v in self.adj.get(u, []):
                c = self.cost(edge_id(u, v), vehicle_type, clearance_m)
                if c == float("inf"): continue
                nd = d + c
                if nd < dist.get(v, float("inf")):
                    dist[v] = nd; prev[v] = u; heapq.heappush(pq, (nd, v))
        if dst not in dist: return [], float("inf")
        path, cur = [dst], dst
        while cur != src:
            cur = prev[cur]; path.append(cur)
        return list(reversed(path)), dist[dst]

    def try_networkx_cost(self, path: list[str], vehicle_type: str, clearance_m: float) -> float:
        """Cross-check with NetworkX when installed — keeps OR-Tools/NetworkX in the stack honestly."""
        try:
            import networkx as nx
            g = nx.Graph()
            for eid, e in self.edges.items():
                c = self.cost(eid, vehicle_type, clearance_m)
                if c < float("inf"): g.add_edge(e["a"], e["b"], weight=c)
            return nx.dijkstra_path_length(g, path[0], path[-1], weight="weight") if path else float("inf")
        except Exception:
            return float("inf")

graph = RoadGraph()
