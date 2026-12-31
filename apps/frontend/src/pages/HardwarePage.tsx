import type { SystemInfo } from "../types/system";
import { formatBytes } from "../utils/format";

interface HardwarePageProps {
  info: SystemInfo | null;
}

export function HardwarePage({ info }: HardwarePageProps) {
  return (
    <div className="space-y-6">
      <header className="border-b border-[#e2dfd7] pb-4">
        <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">Hardware</h1>
        <p className="mt-1 text-sm text-[#5a606b]">
          Detected local compute, memory, and storage capacity used to validate model fit.
        </p>
      </header>

      {!info ? (
        <p className="text-sm text-[#5a606b]">Loading hardware metrics...</p>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            <article className="rounded border border-[#e2dfd7] bg-white p-4">
              <p className="text-xs font-medium uppercase tracking-wider text-[#666d78]">CPU</p>
              <p className="mt-2 text-sm font-semibold text-[#16181d] break-words">
                {info.cpu.model}
              </p>
              <p className="mt-1 font-mono text-xs text-[#5a606b]">
                {info.cpu.physical_cores} physical / {info.cpu.logical_cores} logical cores
              </p>
            </article>

            <article className="rounded border border-[#e2dfd7] bg-white p-4">
              <p className="text-xs font-medium uppercase tracking-wider text-[#666d78]">RAM</p>
              <p className="mt-2 text-sm font-semibold text-[#16181d]">
                {formatBytes(info.memory.total_bytes)} total
              </p>
              <p className="mt-1 font-mono text-xs text-[#5a606b]">
                {formatBytes(info.memory.available_bytes)} available ({info.memory.used_percent}% used)
              </p>
            </article>

            <article className="rounded border border-[#e2dfd7] bg-white p-4">
              <p className="text-xs font-medium uppercase tracking-wider text-[#666d78]">
                Model Storage
              </p>
              <p className="mt-2 text-sm font-semibold text-[#16181d]">
                {formatBytes(info.disk.free_bytes)} free
              </p>
              <p className="mt-1 truncate font-mono text-xs text-[#5a606b]" title={info.disk.path}>
                {info.disk.path}
              </p>
            </article>
          </div>

          <article className="rounded border border-[#e2dfd7] bg-white p-4">
            <p className="text-xs font-medium uppercase tracking-wider text-[#666d78]">
              Available Backends
            </p>
            <p className="mt-2 font-mono text-sm text-[#16181d]">
              {info.available_backends.join(", ")}
            </p>
            <p className="mt-2 text-sm text-[#5a606b]">{info.hardware_detection_note}</p>
          </article>
        </div>
      )}
    </div>
  );
}
