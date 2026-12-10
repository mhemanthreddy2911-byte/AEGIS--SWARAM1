import type { Config } from 'tailwindcss';
export default {
  content: ['./src/**/*.{ts,tsx}'],
  theme: { extend: { colors: { base: '#0B0F19', card: '#111827', emerald2: '#10B981', amber2: '#F59E0B', crimson: '#EF4444', cyan2: '#06B6D4' } } },
  plugins: [],
} satisfies Config;
