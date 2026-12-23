import { useCallback } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import type { MenuItem } from "../../../contexts/ContextMenuContext";

/** The "Edit" item of a material menu: the edit page returns to where it was opened from. */
export function useEditMenuItem(): (materialId: string) => MenuItem {
  const navigate = useNavigate();
  const location = useLocation();
  const from = location.pathname + location.search;

  return useCallback(
    (materialId: string) => ({
      label: "Edit",
      action: () => {
        navigate(`/materials/update?material_id=${materialId}`, { state: { from } });
      },
    }),
    [navigate, from],
  );
}
