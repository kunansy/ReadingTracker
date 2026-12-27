import { useMutation } from "@tanstack/react-query";

import { api, unwrap } from "../../api/client";
import { SnapshotCounts } from "./SnapshotCounts";

import "../../styles/system/system.css";

export function SystemBackupPage() {
  const mut = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/system/backup")),
  });

  return (
    <div className="snapshot">
      <button
        type="button"
        className="submit-button"
        disabled={mut.isPending}
        onClick={() => mut.mutate()}
      >
        {mut.isPending ? "Backing up…" : "Create a backup"}
      </button>

      {mut.data ? (
        <p className="alert success" role="status">
          Success! Backup was created successfully. <SnapshotCounts counts={mut.data} />
        </p>
      ) : null}
      {mut.error ? (
        <p className="alert error" role="alert">
          Error! Backup failed. Reason: {mut.error.message}
        </p>
      ) : null}
    </div>
  );
}
