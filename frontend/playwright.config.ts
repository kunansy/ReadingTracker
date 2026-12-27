import { defineConfig, devices, type Project } from "@playwright/test";

const PORT = 4173;
const IPHONE_UA = devices["iPhone 15 Pro Max"].userAgent;

// iPhone 18 Pro Max is assumed to keep the 6.9" viewport of the 17 Pro Max.
const IPHONE_PRO_MAX = { width: 440, height: 956 };

const phone = {
  browserName: "webkit" as const,
  deviceScaleFactor: 3,
  isMobile: true,
  hasTouch: true,
  userAgent: IPHONE_UA,
};

const SCREENSHOTS_SPEC = "**/screenshots.spec.ts";
const ACCESSIBILITY_SPEC = "**/a11y.spec.ts";
// One desktop and one phone: contrast depends on the theme and the markup on the navigation.
const ACCESSIBILITY_PROJECTS = ["mac-4k-default", "iphone-portrait"];

/**
 * Specs a project never runs. They are left out instead of skipped at run time, because --shard
 * counts skipped tests too and the shards come out uneven.
 */
function ignoredSpecs(projectName = ""): string[] {
  const accessibility = ACCESSIBILITY_PROJECTS.includes(projectName) ? [] : [ACCESSIBILITY_SPEC];
  const screenshots = process.env.SCREENSHOT_DIR ? [] : [SCREENSHOTS_SPEC];
  return [...accessibility, ...screenshots];
}

const PROJECTS: Project[] = [
  { name: "iphone-portrait", use: { ...phone, viewport: IPHONE_PRO_MAX } },
  {
    name: "iphone-landscape",
    use: { ...phone, viewport: { width: IPHONE_PRO_MAX.height, height: IPHONE_PRO_MAX.width } },
  },
  {
    name: "mac-4k-default",
    use: {
      browserName: "chromium",
      viewport: { width: 1920, height: 1080 },
      deviceScaleFactor: 2,
    },
  },
  {
    name: "mac-4k-default-safari",
    use: { browserName: "webkit", viewport: { width: 1920, height: 1080 }, deviceScaleFactor: 2 },
  },
  {
    name: "mac-4k-more-space",
    use: { browserName: "chromium", viewport: { width: 2560, height: 1440 } },
  },
  {
    name: "mac-4k-native",
    use: { browserName: "chromium", viewport: { width: 3840, height: 2160 } },
  },
  {
    name: "guard-phone-320",
    use: { ...phone, deviceScaleFactor: 2, viewport: { width: 320, height: 568 } },
  },
  {
    name: "guard-tablet-768",
    use: { browserName: "chromium", viewport: { width: 768, height: 1024 }, hasTouch: true },
  },
  {
    name: "guard-1024",
    use: { browserName: "chromium", viewport: { width: 1024, height: 768 } },
  },
  {
    name: "guard-1440",
    use: { browserName: "chromium", viewport: { width: 1440, height: 900 } },
  },
];

export default defineConfig({
  testDir: "e2e",
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    trace: "retain-on-failure",
  },
  webServer: {
    command: `npm run build && npm run preview -- --port ${PORT} --strictPort --host 127.0.0.1`,
    url: `http://127.0.0.1:${PORT}`,
    reuseExistingServer: !process.env.CI,
    timeout: 120_000,
  },
  projects: PROJECTS.map((project) => ({ ...project, testIgnore: ignoredSpecs(project.name) })),
});
