import { AlertTriangle, ExternalLink } from "lucide-react";
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  EmptyState,
} from "../ui";
import { formatCategoryLabel, formatDate } from "../../utils/formatters";

export function ImportantChangesCard({ events = [] }) {
  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-[#D99525]" strokeWidth={1.75} />
          <CardTitle>Important Competitor Changes</CardTitle>
        </div>
        <CardDescription>
          High-importance launches, partnerships, pricing, and research shifts
        </CardDescription>
      </CardHeader>

      <CardContent>
        {events.length === 0 ? (
          <EmptyState
            icon={AlertTriangle}
            title="No high-importance changes recorded"
            description="High-importance competitor developments will appear here once extracted."
          />
        ) : (
          <div className="space-y-3">
            {events.map((ev) => (
              <div
                key={ev.id}
                className="rounded-lg border border-[#E6EAF0] border-l-[3px] border-l-[#D99525] bg-[#FFFFFF] p-3.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant="neutral">{ev.competitor_name}</Badge>
                    <Badge variant="warning">{formatCategoryLabel(ev.category)}</Badge>
                  </div>
                  <span className="text-xs text-[#667085] tabular-nums">
                    {formatDate(ev.published_at || ev.collected_at)}
                  </span>
                </div>
                <h4 className="mt-2 text-sm font-semibold text-[#172033]">{ev.title}</h4>
                <p className="mt-1 text-xs leading-5 text-[#667085]">{ev.summary}</p>
                <div className="mt-2 flex justify-end">
                  <a
                    href={ev.source_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-xs font-medium text-[#4F46E5] hover:text-[#4338CA]"
                  >
                    Original Source
                    <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                  </a>
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
