import { useParams } from "react-router-dom";

import { ApiError, errorMessage } from "../../api/client";
import type { CompletedItem, GetMaterialItem } from "../../api/schema";
import { useMaterial, useMaterialAnalytics } from "../../materials/queries";
import { NotFoundMaterials } from "../../components/NotFoundMaterials";
import { QueryStateFromResult } from "../../components/QueryState";
import { ScrollArrows } from "../../components/ScrollArrows";
import { isUuid } from "../../utils/isUuid";
import { CompletedMaterialCard } from "./CompletedMaterialCard";
import { useRereadDialog } from "./useRereadDialog";

import "../../styles/materials/card.css";

const HTTP_NOT_FOUND = 404;

function isCompleted(material: GetMaterialItem): material is CompletedItem {
  return material.started_at != null && material.completed_at != null;
}

export function CompletedMaterialPage() {
  const { materialId = "" } = useParams();
  const isValidId = isUuid(materialId);

  const q = useMaterial(isValidId ? materialId : null);
  // Asked for here as well, so that the strip of the card does not wait for the material.
  useMaterialAnalytics(isValidId ? materialId : null);

  if (!isValidId) {
    return <p className="error">Invalid material id</p>;
  }
  return (
    <QueryStateFromResult
      query={q}
      empty={<NotFoundMaterials kind="completed material" />}
      errorRenderer={(err) =>
        err instanceof ApiError && err.status === HTTP_NOT_FOUND ? (
          <NotFoundMaterials kind="completed material" />
        ) : (
          <p className="error">{errorMessage(err)}</p>
        )
      }
    >
      {(data) => {
        const material = data.material;
        // The notes link here for every material, not only for the completed ones.
        if (!isCompleted(material)) {
          // The cache may still hold the material as it was before the completion.
          return q.isFetching ? <p>Loading…</p> : <NotFoundMaterials kind="completed material" />;
        }

        return (
          <>
            <CompletedMaterial key={material.material_id} material={material} />
            <ScrollArrows />
          </>
        );
      }}
    </QueryStateFromResult>
  );
}

function CompletedMaterial({ material }: { material: CompletedItem }) {
  const rereadDialog = useRereadDialog();

  return (
    <>
      {rereadDialog.titlesError ? (
        <p className="error" role="alert">
          Could not load the rereads: {errorMessage(rereadDialog.titlesError)}
        </p>
      ) : null}
      <CompletedMaterialCard
        material={material}
        isAnalyticsOpen
        isRereading={rereadDialog.isRereading(material.material_id)}
        onReread={rereadDialog.open}
      />
      {rereadDialog.dialog}
    </>
  );
}
