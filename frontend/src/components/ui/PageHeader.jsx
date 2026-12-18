import { cn } from "../../utils/cn";

export function PageHeader({ title, description, badge, actions, className }) {
  return (
    <header
      className={cn(
        "mb-6 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between",
        className
      )}
    >
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-2xl font-semibold tracking-tight text-[#172033]">{title}</h1>
          {badge}
        </div>
        {description ? (
          <p className="mt-1 text-sm leading-5 text-[#667085]">{description}</p>
        ) : null}
      </div>
      {actions ? (
        <div className="flex shrink-0 flex-wrap items-center gap-2.5">{actions}</div>
      ) : null}
    </header>
  );
}
