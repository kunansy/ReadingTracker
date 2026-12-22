interface StreakFlameProps {
  isLit: boolean;
}

const FLAME_PATH =
  "M12 2c.6 3.4-1.2 5.2-2.9 7.1C7.5 10.9 6 12.8 6 15.5 6 19.1 8.7 22 12 22s6-2.9 6-6.5c0-2.3-1.1-4.3-2.5-5.9-.3 1.5-1 2.6-2.1 3.2.5-3.6-.3-7.8-1.4-10.8z";

/** Decorative: the streak length next to it carries the meaning. */
export function StreakFlame({ isLit }: StreakFlameProps) {
  return (
    <svg
      className={`streak-flame${isLit ? " streak-flame--lit" : ""}`}
      viewBox="0 0 24 24"
      aria-hidden="true"
      focusable="false"
    >
      <path d={FLAME_PATH} />
    </svg>
  );
}
