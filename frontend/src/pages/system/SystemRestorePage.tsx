import { useMutation } from "@tanstack/react-query";
import { useId, useState } from "react";

import { api, unwrap } from "../../api/client";
import { SnapshotCounts } from "./SnapshotCounts";

import "../../styles/system/system.css";

export function SystemRestorePage() {
  const [isConfirming, setIsConfirming] = useState(false);
  const warningId = useId();
  const mut = useMutation({
    mutationFn: () => unwrap(api.POST("/api/v1/system/restore")),
  });

  return (
    <div className="snapshot">
      {isConfirming ? (
        <div className="snapshot__confirm" role="alertdialog" aria-describedby={warningId}>
          <p id={warningId}>
            Restoring replaces the current database with the latest backup. Everything added since
            that backup will be lost.
          </p>
          <div className="snapshot__actions">
            <button
              type="button"
              className="submit-button"
              onClick={() => {
                setIsConfirming(false);
                mut.mutate();
              }}
            >
              Replace the database
            </button>
            <button
              type="button"
              className="submit-button"
              autoFocus
              onClick={() => setIsConfirming(false)}
            >
              Cancel
            </button>
          </div>
        </div>
      ) : (
        <button
          type="button"
          className="submit-button"
          disabled={mut.isPending}
          onClick={() => setIsConfirming(true)}
        >
          {mut.isPending ? "Restoring…" : "Restore from backup"}
        </button>
      )}

      {mut.data ? (
        <p className="alert success" role="status">
          Success! Restore was completed successfully. <SnapshotCounts counts={mut.data} />
        </p>
      ) : null}
      {mut.error ? (
        <p className="alert error" role="alert">
          Error! Restore failed. Reason: {mut.error.message}
        </p>
      ) : null}
    </div>
  );
}
