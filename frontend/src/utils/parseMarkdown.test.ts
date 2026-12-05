// @vitest-environment jsdom
import { describe, expect, it } from "vitest";

import { parseMarkdown } from "./parseMarkdown";

function render(src: string): HTMLDivElement {
  const host = document.createElement("div");
  host.innerHTML = parseMarkdown(src);
  return host;
}

describe("parseMarkdown", () => {
  it("renders markdown", () => {
    const host = render("**bold** and `code`");

    expect(host.querySelector("strong")?.textContent).toBe("bold");
    expect(host.querySelector("code")?.textContent).toBe("code");
  });

  it("keeps the inline HTML the editor inserts", () => {
    const host = render('H<sub>2</sub>O, x<sup>2</sup>, <span class="font-code">id</span>');

    expect(host.querySelector("sub")?.textContent).toBe("2");
    expect(host.querySelector("sup")?.textContent).toBe("2");
    expect(host.querySelector("span.font-code")?.textContent).toBe("id");
  });

  it("turns br tags into new lines", () => {
    expect(parseMarkdown("one<br>two<br/>three")).not.toContain("<br");
  });

  it("drops script elements", () => {
    const host = render("before <script>window.hacked = true</script> after");

    expect(host.querySelector("script")).toBeNull();
  });

  it("drops event handler attributes", () => {
    const host = render('<img src="x" onerror="window.hacked = true"> <b onclick="x()">b</b>');

    expect(host.querySelector("img")?.hasAttribute("onerror")).toBe(false);
    expect(host.querySelector("b")?.hasAttribute("onclick")).toBe(false);
  });

  it("drops javascript: links", () => {
    const host = render("[click](javascript:alert(1))");

    expect(host.querySelector("a")?.getAttribute("href") ?? "").not.toContain("javascript:");
  });

  it("drops style, iframe and form elements", () => {
    const host = render(
      '<style>body{display:none}</style><iframe src="https://example.com"></iframe><form action="/x"><input name="a"></form>',
    );

    expect(host.querySelector("style, iframe, form, input")).toBeNull();
  });

  it("drops the attributes that restyle the page or shadow app elements", () => {
    const host = render(
      '<div id="context-menu" name="root" style="position:fixed;inset:0;background:url(https://example.com/x)">cover</div>',
    );

    const cover = host.querySelector("div");
    expect(cover?.getAttributeNames()).toEqual([]);
    expect(cover?.textContent).toBe("cover");
  });

  it("drops media that loads from another host without a click", () => {
    const host = render(
      '<video src="https://example.com/v"></video><audio src="https://example.com/a"></audio><img src="https://example.com/i.png" srcset="https://example.com/2x.png 2x">',
    );

    expect(host.querySelector("video, audio")).toBeNull();
    expect(host.querySelector("img")?.hasAttribute("srcset")).toBe(false);
  });
});
