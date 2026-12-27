import { Component, type ErrorInfo, type ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
  /** The failure is dropped when this changes, so that navigation leaves a broken page. */
  resetKey: string;
  /** Shown instead of the message of a failed page. */
  fallback?: ReactNode;
  reload?: () => void;
}

// React.lazy keeps a failed import, so rendering again cannot load the page: only a reload can.
// The last alternative is what Vite throws for the stylesheet of a chunk.
const CHUNK_LOAD_FAILURE =
  /dynamically imported module|importing a module script failed|error loading dynamically|unable to preload css/i;

function reloadWindow(): void {
  window.location.reload();
}

interface ErrorBoundaryState {
  error: Error | null;
  resetKey: string;
}

export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  override state: ErrorBoundaryState = { error: null, resetKey: this.props.resetKey };

  static getDerivedStateFromError(error: unknown): Partial<ErrorBoundaryState> {
    return { error: error instanceof Error ? error : new Error(String(error)) };
  }

  static getDerivedStateFromProps(
    props: ErrorBoundaryProps,
    state: ErrorBoundaryState,
  ): Partial<ErrorBoundaryState> | null {
    return props.resetKey === state.resetKey ? null : { error: null, resetKey: props.resetKey };
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("A part of the application failed to render", error, info.componentStack);
  }

  override render(): ReactNode {
    const { error } = this.state;
    if (error === null) {
      return this.props.children;
    }
    if (this.props.fallback !== undefined) {
      return this.props.fallback;
    }
    return (
      <div className="page-error" role="alert">
        <p>This page failed to show: {error.message}</p>
        <button
          type="button"
          className="submit-button"
          onClick={() => {
            if (CHUNK_LOAD_FAILURE.test(error.message)) {
              (this.props.reload ?? reloadWindow)();
              return;
            }
            this.setState({ error: null });
          }}
        >
          Try again
        </button>
      </div>
    );
  }
}
