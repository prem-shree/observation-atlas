import { GLYPHS, type GlyphDef, type GlyphName } from "@/lib/icons";

export function Glyph({ name, size = 18, className, style }: { name: GlyphName; size?: number; className?: string; style?: React.CSSProperties }) {
  const g: GlyphDef = GLYPHS[name];
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} className={className} style={style} aria-hidden fill={g.fill ? "currentColor" : "none"}
      stroke={g.fill ? "none" : "currentColor"} strokeWidth={1.6} strokeLinecap="round" strokeLinejoin="round">
      <path d={g.d} />
      {g.circles?.map(([x, y, r]) => <circle key={`${x}-${y}-${r}`} cx={x} cy={y} r={r} />)}
    </svg>
  );
}
export function Logo() {
  return (
    <svg viewBox="0 0 32 32" width={26} height={26} aria-hidden>
      <g fill="none" stroke="currentColor" strokeWidth="1.7"><circle cx="16" cy="16" r="12" /><path d="M16 4c-7 7-7 17 0 24M4 16h24" /></g>
      <circle cx="21.5" cy="10.5" r="4" fill="#d9a657" stroke="#111415" strokeWidth="2" />
    </svg>
  );
}
