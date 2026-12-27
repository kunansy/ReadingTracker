interface PageErrorProps {
  message: string;
  onRetry: () => void;
}

export function PageError({ message, onRetry }: PageErrorProps) {
  return (
    <div className="page-error" role="alert">
      <p>This page failed to show: {message}</p>
      <button type="button" className="submit-button" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
}
