import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata = { title: 'AEGIS-SWARM Command', description: 'Autonomous Emergency Response & Supply Chain Logistics' };
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (<html lang="en"><body>{children}</body></html>);
}
