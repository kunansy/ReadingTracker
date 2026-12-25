import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRef } from "react";
import { useNavigate } from "react-router-dom";

import { api, errorMessage, unwrapEmpty } from "../../api/client";
import type { MenuItem } from "../../contexts/ContextMenuContext";
import { itemsLabel, rereadActionLabel } from "../../materials/format";
import {
  MatchedAuthors,
  MatchedTitle,
  type MaterialSearchMatch,
} from "../../materials/SearchMatch";
import { materialKeys } from "../../materials/queries";
import { REREADING_HEADER_PATH } from "../../materials/routes";
import type { CompletedItem } from "../../api/schema";
import { useCelebration } from "../../motivation/useCelebration";
import { formatDate } from "../../utils/formatDate";
import { MaterialAnalytics } from "./MaterialAnalytics";
import { MaterialCard, materialTitleId } from "./card/MaterialCard";
import { MaterialCardHeader } from "./card/MaterialCardHeader";
import { MaterialFacts } from "./card/MaterialFacts";
import { linkFacts } from "./card/MaterialLink";
import { MaterialTags } from "./card/MaterialTags";
import { useEditMenuItem } from "./card/useEditMenuItem";

interface CompletedMaterialCardProps {
  material: CompletedItem;
  /** 1-based position in the whole list, shown as "position / total". */
  position?: { index: number; total: number };
  /** 0-based position on the page; staggers the entrance. */
  staggerIndex?: number;
  /** The search that found the material: its matches are marked. */
  match?: MaterialSearchMatch;
  isAnalyticsOpen?: boolean;
  /** Whether the material has an open reread; `undefined` while that is not known. */
  isRereading: boolean | undefined;
  /** Asks to read the material once more; `opener` is the control to return the focus to. */
  onReread: (material: CompletedItem, opener: HTMLElement | null) => void;
}

export function CompletedMaterialCard({
  material,
  position,
  staggerIndex = 0,
  match,
  isAnalyticsOpen = false,
  isRereading,
  onReread,
}: CompletedMaterialCardProps) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const editMenuItem = useEditMenuItem();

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

  const actionsButtonRef = useRef<HTMLButtonElement>(null);

  const rereadMenuItems = (): MenuItem[] => {
    if (isRereading === undefined) {
      return [];
    }
    if (isRereading) {
      return [{ label: "Open the reread", action: async () => navigate(REREADING_HEADER_PATH) }];
    }
    return [
      {
        label: rereadActionLabel(material.material_type),
        action: () => {
          onReread(material, actionsButtonRef.current);
        },
      },
    ];
  };

  const materialMenuItems = (): MenuItem[] => [
    editMenuItem(material.material_id),
    ...rereadMenuItems(),
    {
      label: "Open notes",
      action: async () => navigate(`/notes?material_id=${material.material_id}`),
    },
    {
      label: "Add note",
      action: async () => navigate(`/notes/add?material_id=${material.material_id}`),
    },
  ];

  let badge: string | undefined;
  if (material.is_outlined) {
    badge = "Outlined";
  }

  return (
    <MaterialCard
      materialId={material.material_id}
      staggerIndex={staggerIndex}
      getMenuItems={materialMenuItems}
      actionsButtonRef={actionsButtonRef}
    >
      <MaterialCardHeader
        type={material.material_type}
        title={<MatchedTitle text={material.title} match={match} />}
        titleId={materialTitleId(material.material_id)}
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
      <MaterialAnalytics
        materialId={material.material_id}
        describedBy={materialTitleId(material.material_id)}
        isInitiallyOpen={isAnalyticsOpen}
      >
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
          Outline failed: {errorMessage(outlineMut.error)}
        </p>
      ) : null}
    </MaterialCard>
  );
}
