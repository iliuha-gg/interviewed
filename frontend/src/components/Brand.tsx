/** Знак interviewed.: строчная «i» и точка завершения цвета шампанского. */
export function BrandMark({ size = 28 }: { size?: number }) {
  return (
    <svg
      className="brandmark"
      width={size}
      height={size}
      viewBox="0 0 64 64"
      aria-hidden="true"
    >
      <rect width="64" height="64" rx="15" fill="var(--brand-ink)" />
      <rect
        x="20.5"
        y="26"
        width="9.5"
        height="24"
        rx="4.75"
        fill="var(--brand-paper)"
      />
      <circle cx="25.25" cy="16.5" r="5.25" fill="var(--brand-paper)" />
      <circle cx="41.5" cy="45.25" r="4.75" fill="var(--gold)" />
    </svg>
  );
}
/** Словесный знак: строчные буквы и точка — часть имени. */
export function Wordmark() {
  return (
    <span className="wordmark" aria-label="interviewed.">
      interviewed<i aria-hidden="true">.</i>
    </span>
  );
}
export const TAGLINE = "Get ready. Get interviewed.";
