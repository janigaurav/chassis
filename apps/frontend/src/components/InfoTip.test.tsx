import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { InfoTip } from "./InfoTip";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("InfoTip", () => {
  it("flips tooltip alignment to right-0 when near the right viewport edge", () => {
    Object.defineProperty(window, "innerWidth", { value: 375, configurable: true });
    vi.spyOn(HTMLSpanElement.prototype, "getBoundingClientRect").mockReturnValue({
      x: 260,
      y: 40,
      width: 28,
      height: 28,
      top: 40,
      right: 288,
      bottom: 68,
      left: 260,
      toJSON: () => ({}),
    });

    render(<InfoTip label="Parallel Slots" text="Concurrent request slots." />);

    fireEvent.click(screen.getByRole("button", { name: "Help: Parallel Slots" }));
    const tooltip = screen.getByRole("tooltip");
    expect(tooltip.className).toContain("right-0");
    expect(tooltip.className).toContain("max-w-[calc(100vw-2rem)]");
  });

  it("keeps left-0 alignment when there is room on the right", () => {
    Object.defineProperty(window, "innerWidth", { value: 1280, configurable: true });
    vi.spyOn(HTMLSpanElement.prototype, "getBoundingClientRect").mockReturnValue({
      x: 100,
      y: 40,
      width: 24,
      height: 24,
      top: 40,
      right: 124,
      bottom: 64,
      left: 100,
      toJSON: () => ({}),
    });

    render(<InfoTip label="Context Size" text="Token window." />);

    fireEvent.click(screen.getByRole("button", { name: "Help: Context Size" }));
    const tooltip = screen.getByRole("tooltip");
    expect(tooltip.className).toContain("left-0");
  });
});
