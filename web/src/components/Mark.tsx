type MarkProps = {
  size?: number;
};

export function Mark({ size = 24 }: MarkProps) {
  return (
    <svg
      className="mark"
      width={size}
      height={size}
      viewBox="0 0 32 32"
      role="img"
      aria-label="Padstack mark"
    >
      <rect x="14.8" y="8" width="2.4" height="16" rx="1.2" fill="var(--copper-deep)" />
      <rect x="6.5" y="3.5" width="19" height="6" rx="3" fill="var(--copper-soft)" />
      <rect x="6.5" y="13" width="19" height="6" rx="3" fill="var(--copper)" />
      <rect x="6.5" y="22.5" width="19" height="6" rx="3" fill="var(--copper-deep)" />
      <circle cx="16" cy="6.5" r="1.6" fill="var(--bg)" />
      <circle cx="16" cy="16" r="1.6" fill="var(--bg)" />
      <circle cx="16" cy="25.5" r="1.6" fill="var(--bg)" />
    </svg>
  );
}
