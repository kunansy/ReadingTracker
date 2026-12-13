// Runs before the stylesheets so a stored theme is in place for the first paint.
// The key, the values and the colours mirror src/theme/themePreference.ts and applyTheme.ts.
(function () {
  var HEADER_COLORS = { light: "#000000", dark: "#1c1f22" };
  try {
    var stored = localStorage.getItem("theme");
    if (stored !== "light" && stored !== "dark") {
      return;
    }
    document.documentElement.setAttribute("data-theme", stored);
    document.querySelectorAll('meta[name="theme-color"]').forEach(function (meta) {
      meta.setAttribute("content", HEADER_COLORS[stored]);
    });
  } catch {
    // Storage is blocked: the page follows the system theme.
  }
})();
