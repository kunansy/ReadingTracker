import type { BackupResponse } from "../../api/schema";

export function SnapshotCounts({ counts }: { counts: BackupResponse }) {
  return (
    <>
      ({counts.materials_count} materials, {counts.reading_log_count} logs, {counts.notes_count}{" "}
      notes, {counts.cards_count} cards, {counts.repeats_count} repeats, {counts.rereads_count}{" "}
      rereads, {counts.note_repeats_history_count} note repeats)
    </>
  );
}
