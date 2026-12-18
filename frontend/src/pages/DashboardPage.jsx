import { AlertCircle, Calendar, RefreshCw } from "lucide-react";
import {
  ActivityAnalyticsCard,
  AiHighlightsCard,
  CompetitorOverviewGrid,
  HindsightMemoryCard,
  ImportantChangesCard,
  KpiCardsGrid,
  RecentIntelligenceList,
} from "../components/dashboard";
import { Badge, Button, Card, CardContent, CardSkeleton, PageHeader } from "../components/ui";
import { DATE_RANGE_OPTIONS, useWorkspace } from "../context/WorkspaceContext";
import { useDashboardData } from "../hooks/useDashboardData";
import { cn } from "../utils/cn";
import { formatDate, formatDateTime } from "../utils/formatters";

function DashboardSkeleton() {
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <CardSkeleton lines={2} />
        <CardSkeleton lines={2} />
        <CardSkeleton lines={2} />
        <CardSkeleton lines={2} />
      </div>
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <CardSkeleton lines={6} className="xl:col-span-8" />
        <CardSkeleton lines={6} className="xl:col-span-4" />
      </div>
      <CardSkeleton lines={4} />
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
        <CardSkeleton lines={5} className="xl:col-span-7" />
        <CardSkeleton lines={5} className="xl:col-span-5" />
      </div>
    </div>
  );
}

export function DashboardPage() {
  const { dateRange, setDateRange, refreshTick } = useWorkspace();
  const {
    dashboard,
    monitoringStatus,
    systemStatus,
    isLoading,
    isRefreshing,
    error,
    lastFetchedAt,
    refresh,
  } = useDashboardData({ dateRange, refreshTick });

  const todayLabel = formatDate(new Date());

  return (
    <div className="space-y-5">
      <PageHeader
        title="Dashboard"
        description="Your competitive intelligence overview."
        badge={
          <Badge variant="neutral">
            <Calendar className="h-3 w-3" strokeWidth={1.75} />
            {todayLabel}
          </Badge>
        }
        actions={
          <>
            <div className="relative flex items-center">
              <Calendar
                className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-[#667085]"
                strokeWidth={1.75}
              />
              <select
                id="dashboard-date-range"
                name="dashboardDateRange"
                aria-label="Dashboard date range"
                value={dateRange}
                onChange={(e) => setDateRange(e.target.value)}
                className="h-9 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] pr-7 pl-8 text-xs font-medium text-[#172033] hover:bg-[#F5F7FA] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15 cursor-pointer"
              >
                {DATE_RANGE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <Button
              variant="secondary"
              size="md"
              onClick={refresh}
              disabled={isLoading || isRefreshing}
              aria-label="Refresh dashboard"
            >
              <RefreshCw
                className={cn(
                  "h-3.5 w-3.5 text-[#667085]",
                  (isLoading || isRefreshing) && "animate-spin text-[#4F46E5]"
                )}
                strokeWidth={1.75}
              />
              {isRefreshing ? "Refreshing..." : "Refresh"}
            </Button>
          </>
        }
      />

      {error ? (
        <Card className="border-[#B42318]/25 bg-[#B42318]/[0.04]">
          <CardContent className="flex flex-col items-start justify-between gap-3 p-4 sm:flex-row sm:items-center">
            <div className="flex items-start gap-2.5">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-[#B42318]" strokeWidth={1.75} />
              <div>
                <p className="text-sm font-semibold text-[#172033]">
                  Unable to load live dashboard data
                </p>
                <p className="mt-0.5 text-xs text-[#667085]">{error}</p>
              </div>
            </div>
            <Button variant="secondary" size="sm" onClick={refresh}>
              Retry
            </Button>
          </CardContent>
        </Card>
      ) : null}

      {isLoading && !dashboard ? (
        <DashboardSkeleton />
      ) : dashboard ? (
        <>
          <KpiCardsGrid dashboard={dashboard} />

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
            <div className="xl:col-span-8">
              <ActivityAnalyticsCard
                timeline={dashboard.activity_timeline}
                competitors={dashboard.competitor_activity_counts}
              />
            </div>
            <div className="xl:col-span-4">
              <HindsightMemoryCard
                hindsightSummary={dashboard.hindsight_summary}
                systemStatus={systemStatus}
                monitoringStatus={monitoringStatus}
              />
            </div>
          </div>

          <CompetitorOverviewGrid competitors={dashboard.competitor_activity_counts} />

          <div className="grid grid-cols-1 gap-5 xl:grid-cols-12">
            <div className="xl:col-span-7">
              <RecentIntelligenceList events={dashboard.recent_intelligence_events} />
            </div>
            <div className="xl:col-span-5">
              <ImportantChangesCard events={dashboard.important_changes} />
            </div>
          </div>

          <AiHighlightsCard />

          {lastFetchedAt ? (
            <p className="text-right text-[11px] text-[#667085] tabular-nums">
              Dashboard synced from MySQL &amp; FastAPI at {formatDateTime(lastFetchedAt)}
            </p>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
