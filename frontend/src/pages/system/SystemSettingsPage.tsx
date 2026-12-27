import {
  MOTION_PREFERENCES,
  type MotionPreference,
  useMotionPreference,
} from "../../motion/motionPreference";
import {
  THEME_PREFERENCES,
  type ThemePreference,
  useResolvedTheme,
  useThemePreference,
} from "../../theme/themePreference";

import "../../styles/system/system.css";

const THEME_LABELS: Readonly<Record<ThemePreference, string>> = {
  system: "System",
  light: "Light",
  dark: "Dark",
};

const MOTION_LABELS: Readonly<Record<MotionPreference, string>> = {
  calm: "Calm",
  playful: "Playful",
};

const MOTION_HINTS: Readonly<Record<MotionPreference, string>> = {
  calm: "Calm: quiet feedback, confetti only for big milestones.",
  playful: "Playful: confetti and a live streak flame on every action.",
};

export function SystemSettingsPage() {
  const [preference, setPreference] = useThemePreference();
  const [motion, setMotion] = useMotionPreference();
  const resolved = useResolvedTheme();

  return (
    <section className="settings" aria-labelledby="settings-appearance">
      <h3 id="settings-appearance" className="settings__title">
        Appearance
      </h3>
      <fieldset className="theme-switch">
        <legend className="theme-switch__legend">Theme</legend>
        <div className="theme-switch__options">
          {THEME_PREFERENCES.map((option) => (
            <label key={option} className="theme-switch__option">
              <input
                type="radio"
                name="theme"
                value={option}
                checked={preference === option}
                onChange={() => setPreference(option)}
              />
              <span>{THEME_LABELS[option]}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <p className="settings__hint" role="status">
        {preference === "system"
          ? `Follows the device setting, now ${THEME_LABELS[resolved].toLowerCase()}.`
          : "Saved in this browser only."}
      </p>
      <fieldset className="theme-switch" aria-describedby="settings-motion-hint">
        <legend className="theme-switch__legend">Motion</legend>
        <div className="theme-switch__options">
          {MOTION_PREFERENCES.map((option) => (
            <label key={option} className="theme-switch__option">
              <input
                type="radio"
                name="motion"
                value={option}
                checked={motion === option}
                onChange={() => setMotion(option)}
              />
              <span>{MOTION_LABELS[option]}</span>
            </label>
          ))}
        </div>
      </fieldset>
      <p className="settings__hint" id="settings-motion-hint">
        {MOTION_HINTS[motion]}
      </p>
    </section>
  );
}
