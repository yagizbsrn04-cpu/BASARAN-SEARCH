/** The name, followed by its mark: a lens with a point in focus. */
export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span
      className={`inline-flex items-center gap-[0.28em] leading-none font-extrabold tracking-[-0.035em] whitespace-nowrap ${className}`}
    >
      <svg viewBox="0 0 24 24" aria-hidden className="size-[0.95em] shrink-0">
        <circle cx="10" cy="10" r="7.6" fill="none" stroke="var(--ink)" strokeWidth="3.4" />
        <path d="m15.8 15.8 5.4 5.4" stroke="var(--ink)" strokeWidth="3.8" strokeLinecap="round" />
        <circle cx="10" cy="10" r="2.3" fill="var(--ink)" />
      </svg>
      <span>
        <span lang="tr">BAŞARAN</span> <span className="font-medium">SEARCH</span>
      </span>
    </span>
  );
}
