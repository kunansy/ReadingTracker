import { useQuery } from "@tanstack/react-query";

import { api, errorMessage, unwrap } from "../../api/client";
import { NoteGraph } from "../../components/note-graph/NoteGraph";
import { QueryStateFromResult } from "../../components/QueryState";
import { noteKeys } from "../../notes/queries";

/** Every note linked with this one, directly or through other notes. */
export function NoteLinksGraph({ noteId }: { noteId: string }) {
  const graphQ = useQuery({
    queryKey: noteKeys.linksNetwork(noteId),
    queryFn: () =>
      unwrap(api.GET("/api/v1/notes/links-network", { params: { query: { note_id: noteId } } })),
  });

  const loading = <p className="loading">Loading network graph…</p>;

  return (
    <QueryStateFromResult
      query={graphQ}
      loading={loading}
      empty={loading}
      errorRenderer={(err) => (
        <>
          <p className="error" role="alert">
            Failed to load network graph for note: {errorMessage(err)}
          </p>
          <button type="button" className="hint-button" onClick={() => void graphQ.refetch()}>
            Retry
          </button>
        </>
      )}
    >
      {(graph) => (
        <div className="note-network">
          <NoteGraph graph={graph} title="Note links network" />
        </div>
      )}
    </QueryStateFromResult>
  );
}
