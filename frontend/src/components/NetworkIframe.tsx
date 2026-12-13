import { useQuery } from "@tanstack/react-query";

import { api, errorMessage, unwrap } from "../api/client";
import { noteKeys } from "../notes/queries";
import { keepAcrossThemeSwitch } from "../theme/themedQuery";
import { useResolvedTheme } from "../theme/themePreference";

type NetworkIframeProps = {
  noteId: string;
  className?: string;
  title?: string;
};

/**
 * The graph is fetched like the rest of the API and framed through srcDoc: a frame that
 * loaded the URL itself would show an expired session as a raw error body.
 */
export function NetworkIframe({
  noteId,
  className = "iframe",
  title = "Networks graph",
}: NetworkIframeProps) {
  const theme = useResolvedTheme();
  const queryKey = noteKeys.linksNetwork(noteId, theme);
  const graph = useQuery({
    queryKey,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/notes/links-network", {
          params: { query: { note_id: noteId, theme } },
          parseAs: "text",
        }),
      ),
    placeholderData: keepAcrossThemeSwitch(queryKey),
  });

  if (graph.isPending) {
    return (
      <div className={className}>
        <p className="loading">Loading network graph…</p>
      </div>
    );
  }
  if (graph.isError) {
    return (
      <div className={className}>
        <p className="error" role="alert">
          Failed to load network graph for note: {errorMessage(graph.error)}
        </p>
        <button type="button" onClick={() => void graph.refetch()}>
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className={className}>
      <iframe className={className} srcDoc={graph.data} title={title} sandbox="allow-scripts" />
    </div>
  );
}
