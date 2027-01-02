import type { ReactNode } from "react";
import type { NavSection } from "../utils/format";

interface LayoutProps {
  activeSection: NavSection;
  onSelectSection: (section: NavSection) => void;
  statusLabel: string;
  isHealthy: boolean;
  controlPlaneAddress?: string;
  externalAccess?: boolean;
  connectionError?: string | null;
  children: ReactNode;
}

const NAV_ITEMS: { id: NavSection; label: string; phase?: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "models", label: "Models" },
  { id: "runtimes", label: "Runtimes" },
  { id: "integrations", label: "API & Integrations" },
  { id: "monitoring", label: "Monitoring" },
  { id: "settings", label: "Settings" },
  { id: "logs", label: "Logs" },
];

function NavIcon({ id }: { id: NavSection }) {
  const shared = "h-4 w-4 shrink-0";
  switch (id) {
    case "overview":
      return (
        <svg className={shared} viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <rect x="2" y="2" width="5" height="5" stroke="currentColor" strokeWidth="1.5" />
          <rect x="9" y="2" width="5" height="5" stroke="currentColor" strokeWidth="1.5" />
          <rect x="2" y="9" width="5" height="5" stroke="currentColor" strokeWidth="1.5" />
          <rect x="9" y="9" width="5" height="5" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      );
    case "models":
      return (
        <svg className={shared} viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <path d="M8 2L13.5 5V11L8 14L2.5 11V5L8 2Z" stroke="currentColor" strokeWidth="1.5" />
          <path d="M8 8V14M8 8L13.5 5M8 8L2.5 5" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      );
    case "runtimes":
      return (
        <svg className={shared} viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <rect x="2" y="3" width="12" height="4" stroke="currentColor" strokeWidth="1.5" />
          <rect x="2" y="9" width="12" height="4" stroke="currentColor" strokeWidth="1.5" />
          <circle cx="4.5" cy="5" r="0.75" fill="currentColor" />
          <circle cx="4.5" cy="11" r="0.75" fill="currentColor" />
        </svg>
      );
    case "integrations":
      return (
        <svg className={shared} viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <path d="M5 5L2 8L5 11M11 5L14 8L11 11M9 3L7 13" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      );
    case "monitoring":
      return (
        <svg className={shared} viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <path d="M2 11L5.5 7.5L8.5 9.5L14 4" stroke="currentColor" strokeWidth="1.5" />
          <path d="M2 13.5H14" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      );
    case "settings":
      return (
        <svg className={shared} viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <circle cx="8" cy="8" r="2.5" stroke="currentColor" strokeWidth="1.5" />
          <path d="M8 1.5V3.5M8 12.5V14.5M1.5 8H3.5M12.5 8H14.5M3.4 3.4L4.8 4.8M11.2 11.2L12.6 12.6M12.6 3.4L11.2 4.8M4.8 11.2L3.4 12.6" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      );
    case "logs":
      return (
        <svg className={shared} viewBox="0 0 16 16" fill="none" aria-hidden="true">
          <path d="M3 4H13M3 8H11M3 12H9" stroke="currentColor" strokeWidth="1.5" />
        </svg>
      );
  }
}

export function Layout({
  activeSection,
  onSelectSection,
  statusLabel,
  isHealthy,
  controlPlaneAddress = "127.0.0.1:8787",
  externalAccess = false,
  connectionError = null,
  children,
}: LayoutProps) {
  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-[#f7f6f2] text-[#16181d]">
      <aside className="w-full md:w-64 shrink-0 md:sticky md:top-0 md:h-screen md:overflow-y-auto border-b md:border-b-0 md:border-r border-[#e2dfd7] bg-[#fdfcfa] flex flex-col">
        <div className="px-4 py-3 md:px-5 md:py-4 border-b border-[#e2dfd7] flex flex-wrap items-center justify-between gap-2 md:block">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded border border-[#cfd5d2] bg-[#eef5f3] font-mono text-xs font-semibold text-[#0f766e]">
              CH
            </span>
            <div className="min-w-0">
              <p className="text-sm font-semibold tracking-tight text-[#16181d]">Chassis</p>
              <p className="text-xs text-[#5a606b] truncate">Local &amp; Remote Inference</p>
            </div>
          </div>
          <span
            className={`mt-0 md:mt-3 inline-flex shrink-0 items-center gap-1.5 rounded border px-2 py-0.5 text-xs font-medium ${
              isHealthy
                ? "border-[#b9dfd6] bg-[#eef7f5] text-[#0f766e]"
                : "border-[#e7c6c2] bg-[#fdf2f0] text-[#9f2d20]"
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                isHealthy ? "bg-[#0f766e]" : "bg-[#b42318]"
              }`}
            />
            {statusLabel}
          </span>
        </div>

        <nav aria-label="Primary" className="px-3 py-2.5 md:p-4 flex md:flex-col gap-1 overflow-x-auto">
          {NAV_ITEMS.map((item) => {
            const active = item.id === activeSection;
            return (
              <button
                key={item.id}
                type="button"
                aria-current={active ? "page" : undefined}
                onClick={() => onSelectSection(item.id)}
                className={`flex items-center justify-between gap-2 rounded-md px-3 py-2 min-h-10 md:min-h-0 shrink-0 text-left text-sm whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e] ${
                  active
                    ? "bg-[#eef5f3] text-[#0f766e] font-medium"
                    : "text-[#424852] hover:bg-[#f0eee8] hover:text-[#16181d]"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <NavIcon id={item.id} />
                  <span>{item.label}</span>
                </span>
                {item.phase ? (
                  <span className="hidden md:inline text-[11px] font-mono text-[#575d66]">
                    {item.phase}
                  </span>
                ) : null}
              </button>
            );
          })}
        </nav>

        <div className="mt-auto hidden md:block px-5 py-4 border-t border-[#e2dfd7] text-xs text-[#5a606b] space-y-1.5">
          <p className="font-mono text-[#16181d]">{controlPlaneAddress}</p>
          <div className="flex items-center justify-between gap-2">
            <span>{externalAccess ? "Custom binding." : "Localhost only."}</span>
            <a
              href="https://github.com/janigaurav/chassis"
              target="_blank"
              rel="noreferrer"
              aria-label="Chassis GitHub repository"
              className="inline-flex items-center gap-1.5 text-[#5a606b] hover:text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
            >
              <svg className="h-3.5 w-3.5 shrink-0" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
                <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
              </svg>
              <span>GitHub</span>
            </a>
          </div>
        </div>
      </aside>

      <main className="flex-1 min-w-0 p-4 sm:p-6 md:p-8 max-w-7xl flex flex-col">
        <div className="flex-1 min-w-0">
          {connectionError && activeSection !== "overview" ? (
            <div
              role="alert"
              className="mb-5 rounded border border-[#e7c6c2] bg-[#fdf2f0] px-4 py-3 text-sm text-[#8a2318]"
            >
              {connectionError}
            </div>
          ) : null}
          {children}
        </div>
        <footer className="mt-8 pt-4 border-t border-[#e2dfd7] flex flex-wrap items-center justify-between gap-2 text-xs text-[#5a606b] md:hidden">
          <div className="flex flex-wrap items-center gap-2 min-w-0">
            <span className="font-mono text-[#16181d] break-all">{controlPlaneAddress}</span>
            <span>· {externalAccess ? "Custom binding." : "Localhost only."}</span>
          </div>
          <a
            href="https://github.com/janigaurav/chassis"
            target="_blank"
            rel="noreferrer"
            aria-label="Chassis GitHub repository (mobile)"
            className="inline-flex items-center gap-1.5 min-h-9 text-[#5a606b] hover:text-[#16181d] focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-[#0f766e]"
          >
            <svg className="h-3.5 w-3.5 shrink-0" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
              <path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
            </svg>
            <span>GitHub</span>
          </a>
        </footer>
      </main>
    </div>
  );
}
