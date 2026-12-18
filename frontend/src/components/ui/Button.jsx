import { cn } from "../../utils/cn";

const VARIANT_CLASSES = {
  primary:
    "bg-[#4F46E5] text-white border border-transparent hover:bg-[#4338CA] focus-visible:ring-[#4F46E5]",
  secondary:
    "bg-[#FFFFFF] text-[#172033] border border-[#E6EAF0] hover:bg-[#F5F7FA] focus-visible:ring-[#4F46E5]",
  ghost:
    "bg-transparent text-[#667085] border border-transparent hover:bg-[#F5F7FA] hover:text-[#172033] focus-visible:ring-[#4F46E5]",
  danger:
    "bg-[#B42318]/10 text-[#B42318] border border-[#B42318]/20 hover:bg-[#B42318]/15 focus-visible:ring-[#B42318]",
};

const SIZE_CLASSES = {
  sm: "h-8 px-3 text-xs gap-1.5",
  md: "h-9 px-3.5 text-sm gap-2",
  lg: "h-10 px-4 text-sm gap-2",
};

export function Button({
  children,
  variant = "primary",
  size = "md",
  type = "button",
  className,
  disabled = false,
  ...props
}) {
  return (
    <button
      type={type}
      disabled={disabled}
      className={cn(
        "inline-flex items-center justify-center rounded-lg font-medium transition-colors duration-150",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-1",
        "disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer",
        VARIANT_CLASSES[variant] || VARIANT_CLASSES.primary,
        SIZE_CLASSES[size] || SIZE_CLASSES.md,
        className
      )}
      {...props}
    >
      {children}
    </button>
  );
}
