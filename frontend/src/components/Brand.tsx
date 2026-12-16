// ModuLoad mark: two Route Teal walls with a Cargo Amber module between them (vector, theme-aware).
export function BrandMark({ size = 32, title }: { size?: number; title?: string }) {
  return <svg className="brand-mark" width={size} height={Math.round(size * 0.62)} viewBox="0 0 100 62" role={title ? 'img' : undefined} aria-hidden={title ? undefined : true} aria-label={title}>
    <polygon points="0,0 31.2,16.7 31.2,62 0,62" fill="var(--ml-logo-teal)" />
    <polygon points="34.5,27.5 50.3,35.9 66.1,27.5 66.1,62 34.5,62" fill="var(--ml-logo-amber)" />
    <polygon points="69.2,16.7 100,0 100,62 69.2,62" fill="var(--ml-logo-teal)" />
  </svg>;
}

export function Brand({ subtitle = 'Transportation management' }: { subtitle?: string }) {
  return <div className="brand"><BrandMark size={40} /><div><span className="brand-name">ModuLoad</span><span className="brand-subtitle">{subtitle}</span></div></div>;
}
