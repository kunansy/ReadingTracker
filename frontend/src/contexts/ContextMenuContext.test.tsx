// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, test, vi } from "vitest";

import { ActionsButton } from "../components/ActionsButton";
import { ContextMenuProvider, useContextMenu, type MenuItem } from "./ContextMenuContext";

interface CardProps {
  items: MenuItem[];
}

function Card({ items }: CardProps) {
  const { triggers } = useContextMenu();
  return (
    <div data-testid="card" {...triggers(() => items)}>
      <ActionsButton getItems={() => items} />
      <a href="/elsewhere">
        <b>link</b>
      </a>
      <input aria-label="field" />
    </div>
  );
}

function renderCard(items: MenuItem[]) {
  render(
    <ContextMenuProvider>
      <Card items={items} />
      <p>outside</p>
    </ContextMenuProvider>,
  );
}

function twoItems() {
  const edit = vi.fn();
  const remove = vi.fn();
  return {
    edit,
    remove,
    items: [
      { label: "Edit", action: edit },
      { label: "Delete", action: remove },
    ],
  };
}

afterEach(cleanup);

describe("context menu", () => {
  test("opens from the actions button as a menu with focus on the first item", () => {
    const { items } = twoItems();
    renderCard(items);

    fireEvent.click(screen.getByRole("button", { name: "Actions" }));

    expect(screen.getByRole("menu")).toBeTruthy();
    expect(screen.getAllByRole("menuitem").map((el) => el.textContent)).toEqual(["Edit", "Delete"]);
    expect(document.activeElement).toBe(screen.getByRole("menuitem", { name: "Edit" }));
  });

  test("opens on right click and suppresses the browser menu", () => {
    const { items } = twoItems();
    renderCard(items);

    const wasNotPrevented = fireEvent.contextMenu(screen.getByTestId("card"));

    expect(wasNotPrevented).toBe(false);
    expect(screen.getByRole("menu")).toBeTruthy();
  });

  test.each([
    ["a link", () => screen.getByText("link")],
    ["a text field", () => screen.getByLabelText("field")],
  ])("leaves %s inside the item to the browser menu", (_name, target) => {
    const { items } = twoItems();
    renderCard(items);

    const wasNotPrevented = fireEvent.contextMenu(target());

    expect(wasNotPrevented).toBe(true);
    expect(screen.queryByRole("menu")).toBeNull();
  });

  test("leaves the browser menu alone when there is nothing to offer", () => {
    renderCard([]);

    const wasNotPrevented = fireEvent.contextMenu(screen.getByTestId("card"));

    expect(wasNotPrevented).toBe(true);
    expect(screen.queryByRole("menu")).toBeNull();
  });

  test("runs the chosen action and closes", async () => {
    const { items, edit, remove } = twoItems();
    renderCard(items);
    fireEvent.click(screen.getByRole("button", { name: "Actions" }));

    fireEvent.click(screen.getByRole("menuitem", { name: "Delete" }));

    expect(remove).toHaveBeenCalledTimes(1);
    expect(edit).not.toHaveBeenCalled();
    await waitFor(() => {
      expect(screen.queryByRole("menu")).toBeNull();
    });
  });

  test("closes on Escape and returns focus to the button that opened it", () => {
    const { items } = twoItems();
    renderCard(items);
    const button = screen.getByRole("button", { name: "Actions" });
    button.focus();
    fireEvent.click(button);

    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });

    expect(screen.queryByRole("menu")).toBeNull();
    expect(document.activeElement).toBe(button);
  });

  test("moves focus between items with the arrow keys and wraps around", () => {
    const { items } = twoItems();
    renderCard(items);
    fireEvent.click(screen.getByRole("button", { name: "Actions" }));
    const menu = screen.getByRole("menu");

    fireEvent.keyDown(menu, { key: "ArrowDown" });
    expect(document.activeElement).toBe(screen.getByRole("menuitem", { name: "Delete" }));

    fireEvent.keyDown(menu, { key: "ArrowDown" });
    expect(document.activeElement).toBe(screen.getByRole("menuitem", { name: "Edit" }));
  });

  test("closes when Tab moves focus out of the menu", () => {
    const { items } = twoItems();
    renderCard(items);
    fireEvent.click(screen.getByRole("button", { name: "Actions" }));

    fireEvent.keyDown(screen.getByRole("menu"), { key: "Tab" });

    expect(screen.queryByRole("menu")).toBeNull();
  });

  test("returns focus to the first opener when the menu is reopened while open", () => {
    const { items } = twoItems();
    renderCard(items);
    const button = screen.getByRole("button", { name: "Actions" });
    button.focus();
    fireEvent.click(button);

    fireEvent.contextMenu(screen.getByTestId("card"));
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });

    expect(document.activeElement).toBe(button);
  });

  test("closes on a click outside", () => {
    const { items } = twoItems();
    renderCard(items);
    fireEvent.click(screen.getByRole("button", { name: "Actions" }));

    fireEvent.click(screen.getByText("outside"));

    expect(screen.queryByRole("menu")).toBeNull();
  });
});
