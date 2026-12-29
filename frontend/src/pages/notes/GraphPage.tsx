import { useQuery } from "@tanstack/react-query";
import type { SubmitEvent } from "react";
import { useSearchParams } from "react-router-dom";

import { api, errorMessage, unwrap } from "../../api/client";
import { NoteGraph } from "../../components/note-graph/NoteGraph";
import { QueryStateFromResult } from "../../components/QueryState";
import { noteKeys } from "../../notes/queries";
import { formText } from "../../utils/formText";

export function GraphPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const materialId = searchParams.get("material_id") ?? "";

  const q = useQuery({
    queryKey: noteKeys.graph(materialId),
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/notes/graph", {
          params: { query: { material_id: materialId || null } },
        }),
      ),
  });

  const onSubmit = (e: SubmitEvent<HTMLFormElement>) => {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    const mid = formText(fd, "material_id").trim();
    if (mid) {
      setSearchParams({ material_id: mid });
    } else {
      setSearchParams({});
    }
  };

  return (
    <QueryStateFromResult
      query={q}
      empty={<p>Loading…</p>}
      errorRenderer={(err) => (
        <>
          <p className="error" role="alert">
            {errorMessage(err)}
          </p>
          <button type="button" className="hint-button" onClick={() => void q.refetch()}>
            Retry
          </button>
        </>
      )}
    >
      {({ graph, titles }) => (
        <>
          <div className="form">
            <form action="#" method="get" onSubmit={onSubmit}>
              <input
                aria-label="Material"
                className="input"
                list="books"
                name="material_id"
                defaultValue={materialId}
                placeholder="Choose a material"
              />
              <datalist id="books">
                {Object.entries(titles)
                  .sort((a, b) => a[1].localeCompare(b[1]))
                  .map(([id, title]) => (
                    <option key={id} value={id}>
                      «{title}»
                    </option>
                  ))}
              </datalist>
              <button type="submit" className="submit-button">
                Search
              </button>
            </form>
          </div>
          <NoteGraph graph={graph} title="Notes graph" />
        </>
      )}
    </QueryStateFromResult>
  );
}
