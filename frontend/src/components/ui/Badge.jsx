import { cn } from "../../utils/cn";

const BADGE_VARIANTS = {
  neutral: "border-[#E6EAF0] bg-[#F5F7FA] text-[#667085]",
  primary: "border-[#4F46E5]/20 bg-[#4F46E5]/10 text-[#4F46E5]",
  success: "border-[#16A37A]/20 bg-[#16A37A]/10 text-[#16A37A]",
  warning: "border-[#D99525]/25 bg-[#D99525]/10 text-[#D99525]",
  danger: "border-[#B42318]/20 bg-[#B42318]/10 text-[#B42318]",
};

export function Badge({ children, variant = "neutral", className, ...props }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-0.5 text-xs font-medium leading-4",
        BADGE_VARIANTS[variant] || BADGE_VARIANTS.neutral,
        className
      )}
      {...props}
    >
      {children}
    </span>
  );
}
