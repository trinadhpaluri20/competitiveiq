import { ExternalLink } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge } from "../ui";
import { formatCategoryLabel, formatDate, getHostname, getSafeExternalUrl } from "../../utils/formatters";

export function SupportingEventsList({ events = [], compact = false }) {
  if (!events || events.length === 0) {
    return (
      <p className="text-xs text-[#667085]">
        No directly linked source events in this slice.
      </p>
    );
  }

  return (
    <div className={compact ? "space-y-1.5" : "space-y-2"}>
      {events.map((ev) => (
        <div
          key={ev.event_id}
          className="flex flex-col gap-1 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 py-2 text-xs sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="min-w-0 space-y-0.5">
            <div className="flex flex-wrap items-center gap-1.5">
              <Link
                to={`/competitors/${ev.competitor_id}`}
                className="font-semibold text-[#172033] hover:text-[#4F46E5]"
              >
                {ev.competitor_name}
              </Link>
              <Badge variant="neutral" className="text-[10px]">
                {formatCategoryLabel(ev.category)}
              </Badge>
              <span className="text-[11px] text-[#667085] tabular-nums">
                Event #{ev.event_id}
              </span>
              {ev.published_at ? (
                <span className="text-[11px] text-[#667085] tabular-nums">
                  · {formatDate(ev.published_at)}
                </span>
              ) : (
                <span className="text-[11px] text-[#667085] tabular-nums">
                  · Collected {formatDate(ev.collected_at)}
                </span>
              )}
            </div>
            <p className="truncate font-medium text-[#172033]" title={ev.title}>
              {ev.title}
            </p>
          </div>

          {(() => {
            const safeUrl = getSafeExternalUrl(ev.source_url);
            if (!safeUrl) {
              return (
                <span className="shrink-0 text-[11px] text-[#667085]">
                  Source URL unavailable
                </span>
              );
            }
            return (
              <a
                href={safeUrl}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex shrink-0 items-center gap-1 font-medium text-[#4F46E5] hover:underline"
              >
                <span>{getHostname(safeUrl)}</span>
                <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
              </a>
            );
          })()}
        </div>
      ))}
    </div>
  );
}
