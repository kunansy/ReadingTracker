import { useEffect, useRef, useState } from "react";

import type { UnseenItem } from "../api/schema";
import { plural } from "../charts/format";
import { burstFrom, type BurstOrigin, viewportCenter } from "../lib/celebrate";
import { useMotionPreference } from "../motion/motionPreference";
import { useToast } from "../motion/Toaster";
import { achievementLabel } from "./achievementLabels";
import { useAchievements, useAwardAchievements, useMarkAchievementsSeen } from "./queries";

export interface AnnouncerEnvironment {
  burst: typeof burstFrom;
  viewportCenter: () => BurstOrigin;
}

const browserEnvironment: AnnouncerEnvironment = {
  burst: burstFrom,
  viewportCenter,
};

function headline(unseen: readonly UnseenItem[]): string {
  const [first] = unseen;
  if (unseen.length === 1 && first) {
    return achievementLabel(first.kind, first.threshold);
  }
  return `${plural(unseen.length, "achievement")} earned`;
}

interface AchievementDialogProps {
  achievements: readonly UnseenItem[];
  onClose: () => void;
}

function AchievementDialog({ achievements, onClose }: AchievementDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (dialog && !dialog.open) {
      dialog.showModal();
    }
  }, []);

  return (
    <dialog
      ref={dialogRef}
      className="achievement-dialog"
      aria-labelledby="achievement-dialog-title"
      onClose={onClose}
    >
      <p className="achievement-dialog__badge motion-pop" aria-hidden="true">
        ★
      </p>
      <h2 id="achievement-dialog-title" className="achievement-dialog__title">
        {achievements.length === 1 ? "Achievement earned" : headline(achievements)}
      </h2>
      <ul className="achievement-dialog__list">
        {achievements.map((item) => (
          <li key={item.achievement_id}>{achievementLabel(item.kind, item.threshold)}</li>
        ))}
      </ul>
      <form method="dialog">
        <button type="submit" className="achievement-dialog__close">
          Keep going
        </button>
      </form>
    </dialog>
  );
}

interface AchievementAnnouncerProps {
  env?: AnnouncerEnvironment;
}

/**
 * Announces the achievements not shown yet, once each: a toast in the calm tone, a dialog
 * in the playful one. It also stores what was earned outside this page when it mounts.
 */
export function AchievementAnnouncer({ env = browserEnvironment }: AchievementAnnouncerProps) {
  const [motion] = useMotionPreference();
  const { showToast, holdToasts } = useToast();
  const { data } = useAchievements();
  const { mutate: award } = useAwardAchievements();
  const { mutate: markSeen } = useMarkAchievementsSeen();
  // Marking as seen may fail, for a read-only user for one: an id is still announced once.
  const announcedRef = useRef<Set<string>>(new Set());
  const [inDialog, setInDialog] = useState<readonly UnseenItem[]>([]);

  useEffect(() => {
    award();
  }, [award]);

  const unseen = data?.unseen;
  useEffect(() => {
    const fresh = (unseen ?? []).filter((item) => !announcedRef.current.has(item.achievement_id));
    if (fresh.length === 0) {
      return;
    }
    fresh.forEach((item) => announcedRef.current.add(item.achievement_id));

    if (motion === "playful") {
      setInDialog((shown) => [...shown, ...fresh]);
      return;
    }
    env.burst(env.viewportCenter(), "large");
    showToast({
      message: headline(fresh),
      detail:
        fresh.length === 1
          ? "Achievement earned."
          : fresh.map((item) => achievementLabel(item.kind, item.threshold)).join(" · "),
      tone: "milestone",
    });
    markSeen(fresh.map((item) => item.achievement_id));
  }, [unseen, motion, env, showToast, markSeen]);

  // The dialog covers the toasts: they wait for it to close instead of expiring unread.
  const isDialogOpen = inDialog.length > 0;
  useEffect(() => {
    if (!isDialogOpen) {
      return undefined;
    }
    holdToasts(true);
    return () => holdToasts(false);
  }, [isDialogOpen, holdToasts]);

  if (!isDialogOpen) {
    return null;
  }
  return (
    <AchievementDialog
      achievements={inDialog}
      onClose={() => {
        markSeen(inDialog.map((item) => item.achievement_id));
        setInDialog([]);
        // The dialog is in the top layer: particles under it would not be seen.
        env.burst(env.viewportCenter(), "large");
      }}
    />
  );
}
