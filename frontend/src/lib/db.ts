import Dexie, { type Table } from 'dexie';

export interface OfflinePacket { id?: number; kind: string; payload: any; created_at: string; synced: boolean; }
export interface CachedRoute { id?: number; vehicle_callsign: string; path: any; updated_at: string; }

class AegisDB extends Dexie {
  packets!: Table<OfflinePacket, number>;
  routes!: Table<CachedRoute, number>;
  constructor() {
    super('aegis-swarm-offline');
    this.version(1).stores({ packets: '++id, kind, synced, created_at', routes: '++id, vehicle_callsign' });
  }
}
export const db = new AegisDB();

/** Compress an SOS into a LoRa/SMS-sized preview (~120 chars, Base-ish safe). */
export function packetPreview(kind: string, payload: any): string {
  const core = kind === 'sos' ? `SOS|sh=${payload.shelter_id || '?'}|w=${payload.weight_kg || 200}|${(payload.title || '').slice(0, 40)}`
    : kind === 'hazard_report' ? `HZ|${payload.hazard_type || 'flood'}|sev=${payload.severity ?? 0.7}|d=${payload.flood_depth_m ?? 0.5}m|${(payload.name || '').slice(0, 40)}`
    : `DLV|ord=${payload.order_id}|${(payload.note || 'delivered').slice(0, 40)}`;
  return core.slice(0, 120);
}
