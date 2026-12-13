import { useQuery } from "@tanstack/react-query";
import type { SubmitEvent } from "react";
import { useSearchParams } from "react-router-dom";

import { api, unwrap } from "../../api/client";
import { noteKeys } from "../../notes/queries";
import { keepAcrossThemeSwitch } from "../../theme/themedQuery";
import { useResolvedTheme } from "../../theme/themePreference";
import { formText } from "../../utils/formText";

export function GraphPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const materialId = searchParams.get("material_id") ?? "";
  const theme = useResolvedTheme();

  const queryKey = noteKeys.graph(materialId, theme);
  const q = useQuery({
    queryKey,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/notes/graph", {
          params: { query: { material_id: materialId || undefined, theme } },
        }),
      ),
    placeholderData: keepAcrossThemeSwitch(queryKey),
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

  if (q.isLoading) {
    return <p>Loading…</p>;
  }
  if (q.error) {
    return <p className="error">{q.error.message}</p>;
  }

  const data = q.data;
  const titles = data?.titles ?? {};

  return (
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
      {data?.iframe_srcdoc ? (
        <iframe
          title="Notes graph"
          srcDoc={data.iframe_srcdoc}
          // No allow-same-origin: the graph holds note text and must not reach the app.
          sandbox="allow-scripts"
          className="network"
        />
      ) : null}
    </>
  );
}
