import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";

export const TOAST_DURATION_MS = 5000;
export const MAX_TOASTS = 3;

export type ToastTone = "success" | "milestone";

export interface ToastOptions {
  message: string;
  detail?: string;
  tone?: ToastTone;
  durationMs?: number;
}

export interface ToasterEnvironment {
  setTimer: (onElapsed: () => void, delayMs: number) => number;
  clearTimer: (handle: number) => void;
}

interface Toast {
  id: number;
  message: string;
  detail: string | undefined;
  tone: ToastTone;
  durationMs: number;
}

interface ToastActions {
  showToast: (options: ToastOptions) => void;
}

interface ToastList {
  toasts: readonly Toast[];
  dismiss: (id: number) => void;
  env: ToasterEnvironment;
}

const browserEnvironment: ToasterEnvironment = {
  setTimer: (onElapsed, delayMs) => window.setTimeout(onElapsed, delayMs),
  clearTimer: (handle) => window.clearTimeout(handle),
};

// Without a provider a toast is dropped: a page rendered on its own, as in a test, still works.
const ToastActionsContext = createContext<ToastActions>({ showToast: () => undefined });
const ToastListContext = createContext<ToastList>({
  toasts: [],
  dismiss: () => undefined,
  env: browserEnvironment,
});

interface ToasterProviderProps {
  children: ReactNode;
  env?: ToasterEnvironment;
}

export function ToasterProvider({ children, env = browserEnvironment }: ToasterProviderProps) {
  const [toasts, setToasts] = useState<readonly Toast[]>([]);
  const nextId = useRef(1);

  const showToast = useCallback(
    ({ message, detail, tone = "success", durationMs = TOAST_DURATION_MS }: ToastOptions) => {
      const id = nextId.current;
      nextId.current += 1;
      setToasts((shown) =>
        [...shown, { id, message, detail, tone, durationMs }].slice(-MAX_TOASTS),
      );
    },
    [],
  );
  const dismiss = useCallback((id: number) => {
    setToasts((shown) => shown.filter((toast) => toast.id !== id));
  }, []);

  const actions = useMemo(() => ({ showToast }), [showToast]);
  const list = useMemo(() => ({ toasts, dismiss, env }), [toasts, dismiss, env]);

  return (
    <ToastActionsContext.Provider value={actions}>
      <ToastListContext.Provider value={list}>{children}</ToastListContext.Provider>
    </ToastActionsContext.Provider>
  );
}

/** `showToast` keeps its identity, so it is safe in effect and callback dependencies. */
export function useToast(): ToastActions {
  return useContext(ToastActionsContext);
}

interface ToastItemProps {
  toast: Toast;
  onDismiss: (id: number) => void;
  env: ToasterEnvironment;
}

function ToastItem({ toast, onDismiss, env }: ToastItemProps) {
  const { id, durationMs } = toast;

  useEffect(() => {
    const handle = env.setTimer(() => onDismiss(id), durationMs);
    return () => env.clearTimer(handle);
  }, [id, durationMs, onDismiss, env]);

  return (
    <div className={`toast toast--${toast.tone} motion-rise-in`}>
      <div className="toast__text">
        <p className="toast__message">{toast.message}</p>
        {toast.detail ? <p className="toast__detail">{toast.detail}</p> : null}
      </div>
      <button
        type="button"
        className="toast__close"
        aria-label="Dismiss notification"
        onClick={() => onDismiss(id)}
        onKeyDown={(event) => {
          if (event.key === "Escape") {
            onDismiss(id);
          }
        }}
      >
        <span aria-hidden="true">×</span>
      </button>
    </div>
  );
}

/** The live region that shows the toasts; render it once per screen, inside a `ToasterProvider`. */
export function Toaster() {
  const { toasts, dismiss, env } = useContext(ToastListContext);

  return (
    <div className="toaster" role="status" aria-live="polite" aria-atomic="false">
      {toasts.map((toast) => (
        <ToastItem key={toast.id} toast={toast} onDismiss={dismiss} env={env} />
      ))}
    </div>
  );
}
