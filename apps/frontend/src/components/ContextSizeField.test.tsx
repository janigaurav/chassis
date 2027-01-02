import { useState } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ContextSizeField } from "./ContextSizeField";

describe("ContextSizeField", () => {
  it("hides custom input for presets and shows + focuses it only when Custom is selected", () => {
    function Harness() {
      const [val, setVal] = useState("8192");
      return <ContextSizeField id="ctx" label="Context Size" value={val} onChange={setVal} />;
    }

    const { container } = render(<Harness />);

    const selectEl = screen.getByLabelText("Context Size") as HTMLSelectElement;
    expect(selectEl.value).toBe("8192");
    expect(container.querySelector("input")).toBeNull();

    fireEvent.change(selectEl, { target: { value: "32768" } });
    expect(selectEl.value).toBe("32768");
    expect(container.querySelector("input")).toBeNull();

    fireEvent.change(selectEl, { target: { value: "custom" } });
    const customInput = screen.getByLabelText("Context Size") as HTMLInputElement;
    expect(customInput.tagName).toBe("INPUT");
    expect(customInput.value).toBe("32768");
    expect(document.activeElement).toBe(customInput);

    fireEvent.change(customInput, { target: { value: "12288" } });
    expect(customInput.value).toBe("12288");

    fireEvent.change(screen.getByLabelText("Context Size preset"), {
      target: { value: "16384" },
    });
    expect(container.querySelector("input")).toBeNull();
    expect((screen.getByLabelText("Context Size") as HTMLSelectElement).value).toBe("16384");
  });

  it("shows custom input automatically when initial value is not a preset", () => {
    render(
      <ContextSizeField id="ctx" label="Context Size" value="12288" onChange={() => {}} />,
    );

    const presetSelect = screen.getByLabelText("Context Size preset") as HTMLSelectElement;
    const customInput = screen.getByLabelText("Context Size") as HTMLInputElement;
    expect(presetSelect.value).toBe("custom");
    expect(customInput.tagName).toBe("INPUT");
    expect(customInput.value).toBe("12288");
  });
});
