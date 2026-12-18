import { ArrowRight, ExternalLink, Radar } from "lucide-react";
import { Link } from "react-router-dom";
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  EmptyState,
} from "../ui";
import {
  formatCategoryLabel,
  formatDate,
  getImportanceMeta,
} from "../../utils/formatters";

export function RecentIntelligenceList({ events = [] }) {
  return (
    <Card className="h-full">
      <CardHeader className="flex-row items-center justify-between gap-3">
        <div>
          <CardTitle>Recent Intelligence Feed</CardTitle>
          <CardDescription>
            Latest verified announcements processed from monitored sources
          </CardDescription>
        </div>
        <Link
          to="/intelligence"
          className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-[#4F46E5] hover:text-[#4338CA]"
        >
          View All
          <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
        </Link>
      </CardHeader>

      <CardContent>
        {events.length === 0 ? (
          <EmptyState
            icon={Radar}
            title="No intelligence events collected yet"
            description="Run monitoring from the backend or Settings to collect and extract competitor updates."
          />
        ) : (
          <div className="divide-y divide-[#E6EAF0]">
            {events.map((ev) => {
              const impMeta = getImportanceMeta(ev.importance);
              const pubLabel = formatDate(ev.published_at || ev.collected_at);
              return (
                <article key={ev.id} className="py-3.5 first:pt-0 last:pb-0">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant="neutral">{ev.competitor_name}</Badge>
                      <Badge variant="primary">{formatCategoryLabel(ev.category)}</Badge>
                      <Badge variant={impMeta.variant}>{impMeta.label}</Badge>
                    </div>
                    <span className="text-xs text-[#667085] tabular-nums">{pubLabel}</span>
                  </div>

                  <h4 className="mt-2 text-sm font-semibold leading-5 text-[#172033]">
                    {ev.title}
                  </h4>
                  <p className="mt-1 line-clamp-2 text-xs leading-5 text-[#667085]">
                    {ev.summary}
                  </p>

                  <div className="mt-2 flex items-center justify-between gap-2 text-xs">
                    <span className="text-[#667085]">
                      Hindsight:{" "}
                      <span
                        className={
                          ev.hindsight_status === "retained"
                            ? "font-medium text-[#16A37A]"
                            : ev.hindsight_status === "failed"
                              ? "font-medium text-[#D99525]"
                              : "font-medium text-[#667085]"
                        }
                      >
                        {ev.hindsight_status}
                      </span>
                    </span>
                    <a
                      href={ev.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-[#4F46E5] hover:text-[#4338CA]"
                    >
                      Source
                      <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                    </a>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
