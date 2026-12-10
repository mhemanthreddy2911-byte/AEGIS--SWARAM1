import { create } from 'zustand';

type Section = 'map' | 'fleet' | 'warehouses' | 'orders' | 'field' | 'analytics';

interface State {
  user: any; token: string; section: Section; offlineSim: boolean; blackout: boolean;
  vehicles: any[]; warehouses: any[]; shelters: any[]; orders: any[]; hazards: any[];
  graph: any; audit: any[]; alerts: any[]; analytics: any; weather: any;
  feed: any[]; set: (p: Partial<State>) => void; pushFeed: (m: any) => void;
}

export const useStore = create<State>((set) => ({
  user: null, token: '', section: 'map', offlineSim: false, blackout: false,
  vehicles: [], warehouses: [], shelters: [], orders: [], hazards: [], graph: null,
  audit: [], alerts: [], analytics: null, weather: null, feed: [],
  set: (p) => set(p),
  pushFeed: (m) => set((s) => ({ feed: [m, ...s.feed].slice(0, 80) })),
}));
