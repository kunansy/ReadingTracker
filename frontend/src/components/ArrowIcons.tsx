const SIZE = 32;

/** Decorative: the link around it carries the accessible name. */
function ArrowIcon({ className, path }: { className: string; path: string }) {
  return (
    <svg
      className={className}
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
      <path d={path} />
    </svg>
  );
}

export function ArrowLeftIcon() {
  return <ArrowIcon className="arrow-left-icon" path="M27 16H5M13 8l-8 8 8 8" />;
}

export function ArrowRightIcon() {
  return <ArrowIcon className="arrow-right-icon" path="M5 16h22M19 8l8 8-8 8" />;
}
