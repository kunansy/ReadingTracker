import { useCallback } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import type { MenuItem } from "../../../contexts/ContextMenuContext";
import { useEditMenuItem } from "./useEditMenuItem";

/** The menu of a material being read or reread: its notes, its reading log and the edit page. */
export function useReadingMenuItems(): (materialId: string) => MenuItem[] {
  const navigate = useNavigate();
  const location = useLocation();
  const editMenuItem = useEditMenuItem();
  const from = location.pathname + location.search;

  return useCallback(
    (materialId: string): MenuItem[] => [
      editMenuItem(materialId),
      {
        label: "Open notes",
        action: () => {
          navigate(`/notes?material_id=${materialId}`);
        },
      },
      {
        label: "Open reading log",
        action: () => {
          navigate(`/reading_logs?material_id=${materialId}#header`);
        },
      },
      {
        label: "Add note",
        action: () => {
          navigate(`/notes/add?material_id=${materialId}`);
        },
      },
      {
        label: "Add reading log",
        action: () => {
          navigate(`/reading_logs/add?material_id=${materialId}#header`, { state: { from } });
        },
      },
    ],
    [editMenuItem, navigate, from],
  );
}
