interface PlaceholderPageProps {
  title: string;
  phase: string;
  description: string;
  deliverables: string[];
}

export function PlaceholderPage({
  title,
  phase,
  description,
  deliverables,
}: PlaceholderPageProps) {
  return (
    <div className="space-y-6">
      <header className="border-b border-[#e2dfd7] pb-4 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-[#16181d]">{title}</h1>
          <p className="mt-1 text-sm text-[#5a606b]">{description}</p>
        </div>
        <span className="rounded border border-[#d6d2c9] bg-white px-2.5 py-1 font-mono text-xs text-[#5a606b]">
          Scheduled: {phase}
        </span>
      </header>

      <article className="rounded border border-[#e2dfd7] bg-white p-5">
        <h2 className="text-sm font-semibold text-[#16181d]">Planned Capabilities</h2>
        <ul className="mt-3 list-disc pl-5 space-y-1.5 text-sm text-[#424852]">
          {deliverables.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </article>
    </div>
  );
}
