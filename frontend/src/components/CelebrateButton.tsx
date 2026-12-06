import { useRef, type ButtonHTMLAttributes, type ReactNode } from "react";

import { celebrateAtEvent } from "../lib/celebrate";

type Props = ButtonHTMLAttributes<HTMLButtonElement> & {
  children: ReactNode;
};

export function CelebrateButton({
  children,
  className = "",
  type = "button",
  onMouseEnter,
  onMouseLeave,
  ...rest
}: Props) {
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  return (
    <button
      type={type}
      {...rest}
      className={className}
      onMouseEnter={(e) => {
        // Touch screens fire mouseenter on tap, which would burst on every submit.
        if (
          typeof window.matchMedia === "function" &&
          window.matchMedia("(hover: hover)").matches
        ) {
          timeoutRef.current = setTimeout(() => {
            celebrateAtEvent(e);
          }, 150);
        }
        onMouseEnter?.(e);
      }}
      onMouseLeave={(e) => {
        if (timeoutRef.current) {
          clearTimeout(timeoutRef.current);
          timeoutRef.current = null;
        }
        onMouseLeave?.(e);
      }}
    >
      {children}
    </button>
  );
}
