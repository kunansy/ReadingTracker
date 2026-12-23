import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { api, unwrapEmpty } from "../../api/client";
import { ActionsButton } from "../../components/ActionsButton";
import { useContextMenu, type MenuItem } from "../../contexts/ContextMenuContext";
import { itemsLabel } from "../../materials/format";
import {
  MatchedAuthors,
  MatchedTitle,
  type MaterialSearchMatch,
} from "../../materials/SearchMatch";
import { materialKeys } from "../../materials/queries";
import type { CompletedItem } from "../../api/schema";
import { staggerStyle } from "../../motion/stagger";
import { useCelebration } from "../../motivation/useCelebration";
import { formatDate } from "../../utils/formatDate";
import { MaterialAnalytics } from "./MaterialAnalytics";

interface CompletedMaterialCardProps {
  material: CompletedItem;
  /** 1-based position in the whole list, shown as "position / total". */
  position?: { index: number; total: number };
  /** 0-based position on the page; staggers the entrance. */
  staggerIndex?: number;
  /** The search that found the material: its matches are marked. */
  match?: MaterialSearchMatch;
  isAnalyticsOpen?: boolean;
}

export function CompletedMaterialCard({
  material,
  position,
  staggerIndex = 0,
  match,
  isAnalyticsOpen = false,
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

  const il = itemsLabel(material.material_type);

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

      <p>Started at: {formatDate(material.started_at, "UTC")}</p>
      <p>Completed at: {formatDate(material.completed_at, "UTC")}</p>

      <MaterialAnalytics materialId={material.material_id} isInitiallyOpen={isAnalyticsOpen} />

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
