import { useEffect, useState } from "react";
import { cn } from "../../utils/cn";

function getInitials(name) {
  if (!name) {
    return "CO";
  }
  const parts = name
    .trim()
    .split(/[\s/]+/)
    .filter(Boolean);
  if (parts.length === 1) {
    return parts[0].slice(0, 2).toUpperCase();
  }
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

export function CompetitorAvatar({ name, logoUrl, size = "md", className }) {
  const [imgFailed, setImgFailed] = useState(false);

  useEffect(() => {
    setImgFailed(false);
  }, [logoUrl]);

  const sizeClass =
    size === "lg"
      ? "h-12 w-12 text-sm"
      : size === "sm"
      ? "h-8 w-8 text-xs"
      : "h-9 w-9 text-xs";

  if (logoUrl && !imgFailed) {
    return (
      <div
        className={cn(
          "flex shrink-0 items-center justify-center overflow-hidden rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] p-1",
          sizeClass,
          className
        )}
      >
        <img
          src={logoUrl}
          alt={`${name} logo`}
          onError={() => setImgFailed(true)}
          className="h-full w-full object-contain"
        />
      </div>
    );
  }

  return (
    <div
      aria-hidden="true"
      className={cn(
        "flex shrink-0 items-center justify-center rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] font-semibold text-[#172033]",
        sizeClass,
        className
      )}
    >
      {getInitials(name)}
    </div>
  );
}
