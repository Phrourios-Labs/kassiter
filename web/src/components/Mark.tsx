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
      aria-label="Kassiter mark"
    >
      <g fill="none" strokeWidth="3.7" strokeLinecap="round">
        <path d="M11.5 5.5V26.5" stroke="var(--copper)" />
        <path d="M11.5 16L23.3 5.5" stroke="var(--copper-soft)" />
        <path d="M11.5 16L23.3 26.5" stroke="var(--copper-deep)" />
      </g>
      <circle cx="11.5" cy="16" r="4.9" fill="var(--tin)" />
      <circle cx="11.5" cy="16" r="1.7" fill="var(--bg)" />
    </svg>
  );
}
