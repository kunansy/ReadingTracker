import { expect, test } from "@playwright/test";

import { mockApi } from "./support/mockApi";
import { openRoute, type RouteName } from "./support/routes";

/** What a screen reader finds on the page: the roles, their names and their order. */
const STRUCTURE = {
  "materials-reading": `
    - main:
      - navigation "Pagination":
        - button "« Prev" [disabled]
        - 'button "Order: desc, reverse"'
        - button "Next »"
      - button "Actions"
      - heading /Designing Data-Intensive Applications/ [level=2]
      - paragraph: Martin Kleppmann
      - progressbar /Read. Designing Data-Intensive Applications/
      - paragraph: "12 pages left: 12 days at your pace."
      - term: Pages
      - definition: "12"
      - term: Started
      - definition: 2026-11-10
      - term: Link
      - definition:
        - link "example.com"
      - list "Tags":
        - listitem: architecture
        - listitem: databases
        - listitem: распределённые-системы
      - button "Analytics"
      - button "Complete"
      - button "Actions"
      - heading "Чистая архитектура" [level=2]
  `,
  "notes-search": `
    - main:
      - combobox "Material"
      - combobox "Query"
      - group "Search mode":
        - radio "By words" [checked]
        - radio "By meaning"
        - radio "By words and meaning"
      - combobox "Tags"
      - button "Search"
      - status: /Showing the notes for/
      - navigation "Pagination"
      - heading /Designing Data-Intensive Applications/ [level=3]:
        - link /Designing Data-Intensive Applications/
      - 'heading "Chapter: chapter 1" [level=4]'
      - button "Actions"
      - paragraph:
        - button /Note id/
      - paragraph:
        - mark: Replication
        - link /example.com/
      - link "#architecture"
      - link "#databases"
      - link "#распределённые-системы"
      - paragraph: "Page: 12"
      - paragraph: "Links count: 12"
      - separator
      - heading /Чистая архитектура/ [level=3]
  `,
  "notes-one": `
    - main:
      - 'link "Linked note: info 1"'
      - button "Actions"
      - paragraph: "Note number: 12"
      - paragraph: /Replication keeps a copy/
      - link "#architecture"
      - paragraph: "Page: 12 of 12"
      - separator
      - paragraph: "Material authors: Martin Kleppmann"
      - 'link "Note linking here: info 1"'
      - button "Previous linking notes" [disabled]
      - button "Next linking notes"
      - region "Similar notes":
        - heading "Similar notes" [level=3]
        - list "Similar notes":
          - listitem:
            - link /Designing Data-Intensive Applications/
          - listitem:
            - link /Чистая архитектура/
          - listitem:
            - link /SICP/
      - region "Notes sharing tags":
        - heading "Notes sharing tags" [level=3]
        - list "Notes sharing tags":
          - listitem:
            - link /Designing Data-Intensive Applications/
            - list "Shared tags"
      - region "Links graph":
        - heading "Links graph" [level=3]
        - group "Note links network":
          - button "Zoom in"
          - button "Zoom out"
          - button "Fit the graph"
          - list "Notes of the graph":
            - listitem:
              - link /Replication keeps a copy/
          - list "Materials of the graph":
            - listitem:
              - button /Designing Data-Intensive Applications/
          - paragraph: "In a ring: this note"
  `,
  "system-settings": `
    - main:
      - region "Appearance":
        - heading "Appearance" [level=3]
        - group "Theme":
          - radio "System" [checked]
          - radio "Light"
          - radio "Dark"
        - status: Follows the device setting, now light.
        - group "Motion":
          - radio "Calm" [checked]
          - radio "Playful"
        - paragraph: /Calm/
  `,
} satisfies Partial<Record<RouteName, string>>;

for (const [route, structure] of Object.entries(STRUCTURE)) {
  test(`${route} keeps its structure`, async ({ page }) => {
    await mockApi(page);
    await openRoute(page, route as RouteName);

    await expect(page.locator("main")).toMatchAriaSnapshot(structure);
  });
}
