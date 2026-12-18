import { ArrowRight, Building2, Radio } from "lucide-react";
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
import { formatDate, getMonitoringStatusMeta } from "../../utils/formatters";

export function CompetitorOverviewGrid({ competitors = [] }) {
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between gap-3">
        <div>
          <CardTitle>Competitor Overview</CardTitle>
          <CardDescription>
            Monitored AI organizations, configured sources, and recent extracted events
          </CardDescription>
        </div>
        <Link
          to="/competitors"
          className="inline-flex items-center gap-1 text-xs font-medium text-[#4F46E5] hover:text-[#4338CA]"
        >
          Manage
          <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
        </Link>
      </CardHeader>
      <CardContent>
        {competitors.length === 0 ? (
          <EmptyState
            icon={Building2}
            title="No competitors configured"
            description="Add a competitor and public RSS or announcement sources to begin tracking."
          />
        ) : (
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {competitors.map((comp) => {
              const statusMeta = getMonitoringStatusMeta(comp.monitoring_status);
              return (
                <div
                  key={comp.competitor_id}
                  className="flex flex-col justify-between rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] p-4 transition-colors hover:border-[#4F46E5]/35"
                >
                  <div>
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h4 className="truncate text-sm font-semibold text-[#172033]">
                          {comp.competitor_name}
                        </h4>
                        <p className="mt-0.5 text-xs text-[#667085]">
                          {comp.industry || "Artificial Intelligence"}
                        </p>
                      </div>
                      <Badge variant={statusMeta.variant}>
                        <Radio className="h-3 w-3" strokeWidth={1.75} />
                        {statusMeta.label}
                      </Badge>
                    </div>

                    <dl className="mt-4 grid grid-cols-3 gap-2 border-t border-[#E6EAF0] pt-3">
                      <div>
                        <dt className="text-[11px] font-medium text-[#667085]">Sources</dt>
                        <dd className="mt-0.5 text-sm font-semibold text-[#172033] tabular-nums">
                          {comp.source_count ?? 0}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-[11px] font-medium text-[#667085]">Events</dt>
                        <dd className="mt-0.5 text-sm font-semibold text-[#172033] tabular-nums">
                          {comp.event_count ?? 0}
                        </dd>
                      </div>
                      <div>
                        <dt className="text-[11px] font-medium text-[#667085]">Latest</dt>
                        <dd className="mt-0.5 truncate text-xs font-medium text-[#172033] tabular-nums">
                          {formatDate(comp.latest_activity_at, "No events")}
                        </dd>
                      </div>
                    </dl>
                  </div>

                  <div className="mt-4 flex items-center justify-between border-t border-[#E6EAF0] pt-3">
                    <span className="text-xs text-[#667085] tabular-nums">
                      {comp.collected_count ?? 0} announcements
                    </span>
                    <Link
                      to={`/intelligence?competitor_id=${comp.competitor_id}`}
                      className="inline-flex items-center gap-1 text-xs font-medium text-[#4F46E5] hover:text-[#4338CA]"
                    >
                      View details
                      <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
                    </Link>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
