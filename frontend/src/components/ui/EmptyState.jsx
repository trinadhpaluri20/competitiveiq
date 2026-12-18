import { cn } from "../../utils/cn";

export function EmptyState({ icon: Icon, title, description, action, className }) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center rounded-xl border border-dashed border-[#E6EAF0] bg-[#FFFFFF] px-6 py-10 text-center",
        className
      )}
    >
      {Icon ? (
        <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] text-[#667085]">
          <Icon className="h-5 w-5" strokeWidth={1.75} />
        </div>
      ) : null}
      <h3 className="text-sm font-semibold text-[#172033]">{title}</h3>
      {description ? (
        <p className="mt-1 max-w-md text-xs leading-5 text-[#667085]">{description}</p>
      ) : null}
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}
