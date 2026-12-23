import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { api, unwrapEmpty } from "../../api/client";
import { ActionsButton } from "../../components/ActionsButton";
import { useContextMenu, type MenuItem } from "../../contexts/ContextMenuContext";
import { itemsLabel, itemsLabelLower } from "../../materials/format";
import {
  MatchedAuthors,
  MatchedTitle,
  type MaterialSearchMatch,
} from "../../materials/SearchMatch";
import { materialKeys } from "../../materials/queries";
import type { MaterialStatistics } from "../../api/schema";
import { staggerStyle } from "../../motion/stagger";
import { useCelebration } from "../../motivation/useCelebration";
import { outlineNudge } from "../../motivation/pageHints";

interface CompletedMaterialCardProps {
  stats: MaterialStatistics;
  /** 1-based position in the whole list, shown as "position / total". */
  position?: { index: number; total: number };
  /** 0-based position on the page; staggers the entrance. */
  staggerIndex?: number;
  /** The search that found the material: its matches are marked. */
  match?: MaterialSearchMatch;
}

export function CompletedMaterialCard({
  stats: ms,
  position,
  staggerIndex = 0,
  match,
}: CompletedMaterialCardProps) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const { triggers } = useContextMenu();

  const celebrate = useCelebration();
  const outlineMut = useMutation({
    mutationFn: (materialId: string) =>
      unwrapEmpty(
        api.POST("/api/v1/materials/{material_id}/outline", {
          params: { path: { material_id: materialId } },
        }),
      ),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: materialKeys.all });
      void celebrate("outline");
    },
  });

  const materialMenuItems = useCallback(
    (materialId: string): MenuItem[] => [
      {
        label: "Edit",
        action: async () =>
          navigate(`/materials/update?material_id=${materialId}`, {
            state: { from: location.pathname + location.search },
          }),
      },
      {
        label: "Open notes",
        action: async () => navigate(`/notes?material_id=${materialId}`),
      },
      {
        label: "Add note",
        action: async () => navigate(`/notes/add?material_id=${materialId}`),
      },
    ],
    [navigate, location.pathname, location.search],
  );

  const material = ms.material;
  const il = itemsLabel(material.material_type);
  const ill = itemsLabelLower(material.material_type);
  const nudge = outlineNudge(ms.notes_count, material.is_outlined);

  return (
    <div
      id={material.material_id}
      className="material hover motion-rise-in"
      style={staggerStyle(staggerIndex)}
      {...triggers(() => materialMenuItems(material.material_id))}
    >
      <ActionsButton getItems={() => materialMenuItems(material.material_id)} />
      {position && (
        <p className="little-text">
          {position.index} / {position.total}
        </p>
      )}
      <p>
        Title: «<MatchedTitle text={material.title} match={match} />»
      </p>
      <p>
        Author: <MatchedAuthors text={material.authors} match={match} />
      </p>
      <p>
        {il}: {material.pages}
      </p>
      <p>Type: {material.material_type}</p>
      {material.tags.length > 0 && <p>Tags: {material.tags.join(", ")}</p>}
      {material.link && <p>Link: {material.link}</p>}
      <p>Is outlined: {material.is_outlined ? "Yes" : "No"}</p>

      <hr title="Analytics" />

      <p>Started at: {ms.started_at}</p>
      <p>Completed at: {ms.completed_at}</p>
      <p>Total duration: {ms.total_reading_duration}</p>
      <p>Notes count: {ms.notes_count}</p>
      <p>Was being reading: {ms.duration} days</p>
      <p>Lost time: {ms.lost_time} days</p>
      <p>
        Mean: {ms.mean} {ill} per day
      </p>

      {ms.max_record && ms.min_record && (
        <>
          <hr title="Min/max" />
          <p>
            Max: {ms.max_record.count} {ill}, {ms.max_record.date}
          </p>
          <p>
            Min: {ms.min_record.count} {ill}, {ms.min_record.date}
          </p>
        </>
      )}

      {nudge ? <p className="page-hint">{nudge}</p> : null}
      {!material.is_outlined && (
        <form
          className="outline"
          title={`Mark the material id=${material.material_id} as outlined`}
          onSubmit={(e) => {
            e.preventDefault();
            outlineMut.mutate(material.material_id);
          }}
        >
          <button type="submit" className="submit-button" disabled={outlineMut.isPending}>
            Outline
          </button>
        </form>
      )}
      {outlineMut.error ? (
        <p className="error" role="alert">
          Outline failed: {outlineMut.error.message}
        </p>
      ) : null}
    </div>
  );
}
