import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from "react";

import { useLongPress, type LongPressHandlers } from "../hooks/useLongPress";
import { clampToViewport, type Point } from "../lib/clampToViewport";

export type MenuItem = {
  label: string;
  action: () => void | Promise<void>;
};

export type MenuTriggers = LongPressHandlers & {
  onContextMenu: (e: MouseEvent) => void;
};

/** The browser has its own menu for these: open a link in a new tab, copy it, paste a text. */
const OWN_BROWSER_MENU = "a[href], input, textarea, select";

type Ctx = {
  open: (x: number, y: number, items: MenuItem[]) => void;
  close: () => void;
  triggers: (getItems: () => MenuItem[]) => MenuTriggers;
};

type OpenMenu = Point & { items: MenuItem[] };

const ContextMenuContext = createContext<Ctx | null>(null);

export function ContextMenuProvider({ children }: { children: ReactNode }) {
  const [menu, setMenu] = useState<OpenMenu | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const returnFocusRef = useRef<Element | null>(null);
  const bindLongPress = useLongPress();

  const close = useCallback(() => {
    setMenu(null);
  }, []);

  const open = useCallback((x: number, y: number, items: MenuItem[]) => {
    if (items.length === 0) {
      return;
    }
    // Reopening from an open menu would otherwise remember a menu item that is about to vanish.
    if (menuRef.current === null) {
      returnFocusRef.current = document.activeElement;
    }
    setMenu({ x, y, items });
  }, []);

  const triggers = useCallback(
    (getItems: () => MenuItem[]): MenuTriggers => ({
      ...bindLongPress((point) => {
        window.getSelection()?.removeAllRanges();
        open(point.x, point.y, getItems());
      }),
      onContextMenu: (e) => {
        if (e.target instanceof Element && e.target.closest(OWN_BROWSER_MENU)) {
          return;
        }
        const items = getItems();
        if (items.length === 0) {
          return;
        }
        e.preventDefault();
        open(e.clientX, e.clientY, items);
      },
    }),
    [bindLongPress, open],
  );

  useEffect(() => {
    if (!menu) {
      return;
    }
    const hide = (e: Event) => {
      const target = e.target;
      if (target instanceof Element && target.closest("#context-menu")) {
        return;
      }
      close();
    };
    window.addEventListener("click", hide);
    window.addEventListener("scroll", hide, true);
    return () => {
      window.removeEventListener("click", hide);
      window.removeEventListener("scroll", hide, true);
    };
  }, [menu, close]);

  useLayoutEffect(() => {
    const el = menuRef.current;
    if (!menu || !el) {
      return;
    }
    const box = el.getBoundingClientRect();
    const next = clampToViewport(menu, box, {
      width: window.innerWidth,
      height: window.innerHeight,
    });
    if (next.x !== menu.x || next.y !== menu.y) {
      setMenu({ ...menu, ...next });
      return;
    }
    el.querySelector<HTMLElement>('[role="menuitem"]')?.focus({ preventScroll: true });
  }, [menu]);

  useEffect(() => {
    if (menu) {
      return;
    }
    const previous = returnFocusRef.current;
    returnFocusRef.current = null;
    if (previous instanceof HTMLElement && previous.isConnected) {
      previous.focus({ preventScroll: true });
    }
  }, [menu]);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.stopPropagation();
      close();
      return;
    }
    if (e.key === "Tab") {
      close();
      return;
    }
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") {
      return;
    }
    e.preventDefault();
    const items = Array.from(e.currentTarget.querySelectorAll<HTMLElement>('[role="menuitem"]'));
    const current = items.indexOf(document.activeElement as HTMLElement);
    const step = e.key === "ArrowDown" ? 1 : -1;
    items[(current + step + items.length) % items.length]?.focus();
  };

  const value = useMemo(() => ({ open, close, triggers }), [open, close, triggers]);

  return (
    <ContextMenuContext.Provider value={value}>
      {children}
      {menu ? (
        <>
          <div className="context-menu__backdrop" aria-hidden="true" />
          <div
            ref={menuRef}
            id="context-menu"
            className="context-menu"
            role="menu"
            tabIndex={-1}
            style={{ left: menu.x, top: menu.y }}
            onKeyDown={onKeyDown}
          >
            {menu.items.map((it, i) => (
              <button
                key={`${it.label}-${i}`}
                type="button"
                role="menuitem"
                className="context-menu__item"
                onClick={(e) => {
                  e.stopPropagation();
                  void Promise.resolve(it.action()).finally(close);
                }}
              >
                {it.label}
              </button>
            ))}
          </div>
        </>
      ) : null}
    </ContextMenuContext.Provider>
  );
}

export function useContextMenu(): Ctx {
  const v = useContext(ContextMenuContext);
  if (!v) {
    throw new Error("useContextMenu requires ContextMenuProvider");
  }
  return v;
}
