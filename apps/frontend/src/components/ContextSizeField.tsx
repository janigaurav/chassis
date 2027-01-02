import { useEffect, useRef, useState, type ReactNode } from "react";

export interface ContextSizePreset {
  value: string;
  label: string;
}

export const CONTEXT_SIZE_PRESETS: readonly ContextSizePreset[] = [
  { value: "2048", label: "2,048 (2K)" },
  { value: "4096", label: "4,096 (4K)" },
  { value: "8192", label: "8,192 (8K)" },
  { value: "16384", label: "16,384 (16K)" },
  { value: "32768", label: "32,768 (32K)" },
  { value: "65536", label: "65,536 (64K)" },
  { value: "131072", label: "131,072 (128K)" },
];

interface ContextSizeFieldProps {
  id: string;
  label: string;
  value: string;
  onChange: (nextValue: string) => void;
  min?: number;
  max?: number;
  labelClassName?: string;
  hint?: ReactNode;
}

export function ContextSizeField({
  id,
  label,
  value,
  onChange,
  min = 256,
  max = 1048576,
  labelClassName = "block text-sm font-medium text-[#2d323b]",
  hint,
}: ContextSizeFieldProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const focusPendingRef = useRef(false);
  const [customSelected, setCustomSelected] = useState(false);

  const presets = CONTEXT_SIZE_PRESETS.filter((preset) => {
    const num = Number.parseInt(preset.value, 10);
    return num >= min && num <= max;
  });
  const trimmed = value.trim();
  const isPreset = presets.some((preset) => preset.value === trimmed);
  const showCustomInput = customSelected || !isPreset;
  const selectValue = showCustomInput ? "custom" : trimmed;
  const customInputId = `${id}-custom`;

  useEffect(() => {
    if (showCustomInput && focusPendingRef.current) {
      focusPendingRef.current = false;
      inputRef.current?.focus();
      inputRef.current?.select();
    }
  }, [showCustomInput]);

  function handlePresetSelect(next: string) {
    if (next === "custom") {
      focusPendingRef.current = true;
      setCustomSelected(true);
      return;
    }
    focusPendingRef.current = false;
    setCustomSelected(false);
    onChange(next);
  }

  return (
    <div>
      {hint ? (
        <div className="flex items-center gap-1.5">
          <label htmlFor={showCustomInput ? customInputId : id} className={labelClassName}>
            {label}
          </label>
          {hint}
        </div>
      ) : (
        <label htmlFor={showCustomInput ? customInputId : id} className={labelClassName}>
          {label}
        </label>
      )}
      <div className="mt-1 flex flex-wrap gap-2">
        <select
          id={showCustomInput ? undefined : id}
          aria-label={showCustomInput ? `${label} preset` : undefined}
          value={selectValue}
          onChange={(e) => handlePresetSelect(e.target.value)}
          className={`${
            showCustomInput ? "min-w-[125px] flex-1" : "w-full"
          } rounded border border-[#d6d2c9] bg-white px-2.5 py-2 font-mono text-sm text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]`}
        >
          {presets.map((preset) => (
            <option key={preset.value} value={preset.value}>
              {preset.label}
            </option>
          ))}
          <option value="custom">Custom</option>
        </select>
        {showCustomInput ? (
          <input
            ref={inputRef}
            id={customInputId}
            type="text"
            inputMode="numeric"
            pattern="[0-9]*"
            placeholder={`Custom (${min}-${max})`}
            value={value}
            onChange={(e) => onChange(e.target.value)}
            className="min-w-[110px] flex-1 rounded border border-[#d6d2c9] bg-white px-3 py-2 font-mono text-sm text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
          />
        ) : null}
      </div>
    </div>
  );
}
