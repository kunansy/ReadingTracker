const SIZE = 32;

/** Decorative: the link around it carries the accessible name. */
export function ArrowLeftIcon() {
  return (
    <svg
      className="arrow-left-icon"
      width={SIZE}
      height={SIZE}
      viewBox="0 0 32 32"
      fill="none"
      stroke="currentColor"
      strokeWidth="3"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      <path d="M27 16H5M13 8l-8 8 8 8" />
    </svg>
  );
}
