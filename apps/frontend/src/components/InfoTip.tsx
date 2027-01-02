import { useEffect, useId, useRef, useState } from "react";

interface InfoTipProps {
  label: string;
  text: string;
}

export function InfoTip({ label, text }: InfoTipProps) {
  const [open, setOpen] = useState(false);
  const [hovered, setHovered] = useState(false);
  const [alignRight, setAlignRight] = useState(false);
  const containerRef = useRef<HTMLSpanElement>(null);
  const tipId = useId();
  const visible = open || hovered;

  useEffect(() => {
    if (!visible) {
      return;
    }
    const rect = containerRef.current?.getBoundingClientRect();
    if (rect && typeof window !== "undefined" && window.innerWidth > 0) {
      const fitsLeft = rect.left + 264 <= window.innerWidth - 16;
      const fitsRight = rect.right >= 264;
      setAlignRight(!fitsLeft && fitsRight);
    }
  }, [visible]);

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
        className="group inline-flex h-7 w-7 md:h-6 md:w-6 -my-1 items-center justify-center rounded-full focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
      >
        <span className="inline-flex h-4 w-4 items-center justify-center rounded-full border border-[#d6d2c9] bg-[#f7f6f2] font-mono text-[10px] font-semibold text-[#5a606b] group-hover:border-[#0f766e] group-hover:text-[#0f766e]">
          ?
        </span>
      </button>
      {visible ? (
        <span
          id={tipId}
          role="tooltip"
          className={`absolute ${
            alignRight ? "right-0" : "left-0"
          } top-full z-30 mt-1.5 w-64 max-w-[calc(100vw-2rem)] rounded-md border border-[#d6d2c9] bg-[#fdfcfa] p-2.5 text-left text-xs font-normal leading-relaxed text-[#2d323b] shadow-sm`}
        >
          {text}
        </span>
      ) : null}
    </span>
  );
}
