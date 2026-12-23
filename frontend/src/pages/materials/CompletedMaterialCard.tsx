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
import { MaterialCardHeader } from "./card/MaterialCardHeader";
import { MaterialFacts } from "./card/MaterialFacts";
import { linkFacts } from "./card/MaterialLink";
import { MaterialTags } from "./card/MaterialTags";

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

  let badge: string | undefined;
  if (material.is_outlined) {
    badge = "Outlined";
  }

  return (
    <div
      id={material.material_id}
      className="material material-card hover motion-rise-in"
      style={staggerStyle(staggerIndex)}
      {...triggers(() => materialMenuItems(material.material_id))}
    >
      <ActionsButton getItems={() => materialMenuItems(material.material_id)} />
      <MaterialCardHeader
        type={material.material_type}
        title={<MatchedTitle text={material.title} match={match} />}
        authors={<MatchedAuthors text={material.authors} match={match} />}
        position={position}
        badge={badge}
      />
      <MaterialFacts
        facts={[
          { label: itemsLabel(material.material_type), value: material.pages },
          { label: "Started", value: formatDate(material.started_at, "UTC") },
          { label: "Completed", value: formatDate(material.completed_at, "UTC") },
          ...linkFacts(material.link),
        ]}
      />
      <MaterialTags tags={material.tags} />
      <MaterialAnalytics materialId={material.material_id} isInitiallyOpen={isAnalyticsOpen}>
        {material.is_outlined ? null : (
          <form
            className="outline"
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
      </MaterialAnalytics>
      {outlineMut.error ? (
        <p className="error" role="alert">
          Outline failed: {outlineMut.error.message}
        </p>
      ) : null}
    </div>
  );
}
