import { useEffect, useId, useRef, useState } from "react";

interface InfoTipProps {
  label: string;
  text: string;
}

export function InfoTip({ label, text }: InfoTipProps) {
  const [open, setOpen] = useState(false);
  const [hovered, setHovered] = useState(false);
  const containerRef = useRef<HTMLSpanElement>(null);
  const tipId = useId();
  const visible = open || hovered;

  useEffect(() => {
    if (!open) {
      return;
    }
    function handleOutside(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    function handleKey(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      document.removeEventListener("keydown", handleKey);
    };
  }, [open]);

  return (
    <span
      ref={containerRef}
      className="relative inline-flex items-center align-middle"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
    >
      <button
        type="button"
        aria-label={`Help: ${label}`}
        aria-expanded={visible}
        aria-controls={visible ? tipId : undefined}
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex h-4 w-4 items-center justify-center rounded-full border border-[#d6d2c9] bg-[#f7f6f2] font-mono text-[10px] font-semibold text-[#5a606b] hover:border-[#0f766e] hover:text-[#0f766e] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
      >
        ?
      </button>
      {visible ? (
        <span
          id={tipId}
          role="tooltip"
          className="absolute left-0 top-full z-30 mt-1.5 w-64 rounded-md border border-[#d6d2c9] bg-[#fdfcfa] p-2.5 text-left text-xs font-normal leading-relaxed text-[#2d323b] shadow-sm"
        >
          {text}
        </span>
      ) : null}
    </span>
  );
}
