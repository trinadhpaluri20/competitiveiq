import { ArrowRight, Clock, Play } from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui";
import { formatDateTime } from "../../utils/formatters";

export function MonitoringAndSourceCard({
  monitoring,
  formEnabled,
  formInterval,
  formMaxItems,
  isRunningManual = false,
  manualMessage = "",
  onToggleEnabled,
  onIntervalChange,
  onMaxItemsChange,
  onRunManualMonitoring,
}) {
  return (
    <Card>
      <CardHeader className="border-b border-[#E6EAF0] pb-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle>Automatic Monitoring &amp; Scheduler</CardTitle>
              <Badge variant={monitoring?.scheduler_running ? "success" : "warning"}>
                {monitoring?.scheduler_running ? "Scheduler Running" : "Scheduler Stopped"}
              </Badge>
              <Badge variant="neutral">
                {monitoring?.execution_mode || "single_worker"}
              </Badge>
            </div>
            <CardDescription>
              Manages the APScheduler single-worker background job and pending extraction batch size
            </CardDescription>
          </div>

          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={onRunManualMonitoring}
            disabled={isRunningManual}
          >
            <Play className="h-3.5 w-3.5" strokeWidth={1.75} />
            {isRunningManual ? "Running Pipeline..." : "Run Monitoring Now"}
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-5 p-5">
        {manualMessage ? (
          <div className="rounded-lg border border-[#16A37A]/25 bg-[#16A37A]/10 px-3.5 py-2.5 text-xs text-[#172033]">
            {manualMessage}
          </div>
        ) : null}

        {/* Editable Monitoring Controls */}
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3.5">
            <label
              htmlFor="settings-monitoring-enabled"
              className="flex items-center justify-between gap-3 cursor-pointer"
            >
              <div>
                <span className="block text-xs font-semibold text-[#172033]">
                  Automatic Monitoring
                </span>
                <span className="mt-0.5 block text-[11px] text-[#667085]">
                  Enable periodic scheduled runs
                </span>
              </div>
              <input
                id="settings-monitoring-enabled"
                name="monitoringEnabled"
                type="checkbox"
                aria-label="Enable automatic monitoring scheduler"
                checked={formEnabled}
                onChange={(e) => onToggleEnabled(e.target.checked)}
                className="h-4 w-4 accent-[#4F46E5] cursor-pointer"
              />
            </label>
          </div>

          <div>
            <label
              htmlFor="settings-interval-minutes"
              className="mb-1.5 block text-xs font-semibold text-[#172033]"
            >
              Monitoring Interval (minutes)
            </label>
            <input
              id="settings-interval-minutes"
              name="monitoringIntervalMinutes"
              type="number"
              min={1}
              max={10080}
              autoComplete="off"
              value={formInterval}
              onChange={(e) => onIntervalChange(e.target.value)}
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs text-[#172033] tabular-nums focus:border-[#4F46E5] focus:outline-none"
            />
            <p className="mt-1 text-[11px] text-[#667085]">Allowed range: 1 – 10,080 min</p>
          </div>

          <div>
            <label
              htmlFor="settings-max-items"
              className="mb-1.5 block text-xs font-semibold text-[#172033]"
            >
              Max Extractions Per Run
            </label>
            <input
              id="settings-max-items"
              name="monitoringMaxItems"
              type="number"
              min={1}
              max={100}
              autoComplete="off"
              value={formMaxItems}
              onChange={(e) => onMaxItemsChange(e.target.value)}
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs text-[#172033] tabular-nums focus:border-[#4F46E5] focus:outline-none"
            />
            <p className="mt-1 text-[11px] text-[#667085]">Respects Groq OTPM pacing</p>
          </div>
        </div>

        {/* Live Telemetry Counters */}
        <dl className="grid grid-cols-2 gap-3 rounded-xl border border-[#E6EAF0] bg-[#F5F7FA] p-4 text-xs sm:grid-cols-3 xl:grid-cols-6">
          <div>
            <dt className="text-[11px] text-[#667085]">Monitoring Status</dt>
            <dd className="mt-1 font-semibold text-[#172033]">
              {monitoring?.monitoring_status || "unknown"}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-[#667085]">Configured Sources</dt>
            <dd className="mt-1 font-semibold text-[#172033] tabular-nums">
              {monitoring?.active_source_count ?? 0} active / {monitoring?.source_count ?? 0} total
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-[#667085]">Pending Queue</dt>
            <dd className="mt-1 font-semibold text-[#172033] tabular-nums">
              {monitoring?.pending_processing_count ?? 0}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-[#667085]">Failed Extractions</dt>
            <dd className="mt-1 font-semibold text-[#172033] tabular-nums">
              {monitoring?.failed_processing_count ?? 0}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-[#667085]">Last Monitoring Run</dt>
            <dd className="mt-1 font-semibold text-[#172033] tabular-nums">
              {formatDateTime(monitoring?.last_run_at, "Not run yet")}
            </dd>
          </div>
          <div>
            <dt className="text-[11px] text-[#667085]">Next Scheduled Run</dt>
            <dd className="mt-1 font-semibold text-[#172033] tabular-nums">
              {monitoring?.scheduler_running
                ? formatDateTime(monitoring?.next_scheduled_run_at, "Pending")
                : "Paused"}
            </dd>
          </div>
        </dl>

        {/* Source Management Shortcut */}
        <div className="flex flex-col gap-2 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2 text-xs text-[#667085]">
            <Clock className="h-4 w-4 text-[#4F46E5]" strokeWidth={1.75} />
            <span>
              Add, pause, edit, or remove competitor RSS feeds and webpages on the Competitors page.
            </span>
          </div>
          <Link
            to="/competitors"
            className="inline-flex shrink-0 items-center gap-1.5 text-xs font-semibold text-[#4F46E5] hover:underline"
          >
            <span>Manage Competitor Sources</span>
            <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
          </Link>
        </div>
      </CardContent>
    </Card>
  );
}
