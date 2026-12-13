import {
  THEME_PREFERENCES,
  type ThemePreference,
  useResolvedTheme,
  useThemePreference,
} from "../../theme/themePreference";

const THEME_LABELS: Readonly<Record<ThemePreference, string>> = {
  system: "System",
  light: "Light",
  dark: "Dark",
};

export function SystemSettingsPage() {
  const [preference, setPreference] = useThemePreference();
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
    </section>
  );
}
