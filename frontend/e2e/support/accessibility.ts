import { AxeBuilder } from "@axe-core/playwright";
import type { Page } from "@playwright/test";

const WCAG_A_AND_AA = ["wcag2a", "wcag2aa"];

/** Every element that breaks a rule of WCAG 2.0 A or AA, with the rule and what is wrong. */
export async function accessibilityFailures(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page }).withTags(WCAG_A_AND_AA).analyze();
  return results.violations.flatMap(({ id, nodes }) =>
    nodes.map((node) => `${id}: ${node.target.join(" ")}: ${node.failureSummary ?? ""}`),
  );
}
