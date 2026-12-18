import { cn } from "../../utils/cn";

export function Skeleton({ className, ...props }) {
  return (
    <div
      className={cn("animate-pulse rounded-lg bg-[#EEF2F6]", className)}
      aria-hidden="true"
      {...props}
    />
  );
}

export function CardSkeleton({ lines = 3, className }) {
  return (
    <div
      className={cn(
        "rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] p-5 shadow-[0_1px_2px_rgba(23,32,51,0.04)]",
        className
      )}
    >
      <Skeleton className="h-4 w-1/3" />
      <div className="mt-4 space-y-2.5">
        {Array.from({ length: lines }).map((_, idx) => (
          <Skeleton
            key={idx}
            className={cn("h-3.5", idx === lines - 1 ? "w-2/3" : "w-full")}
          />
        ))}
      </div>
    </div>
  );
}
