import {
  Activity,
  Bot,
  Brain,
  Clock,
  Database,
  Globe,
  RefreshCw,
  Server,
} from "lucide-react";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui";
import { formatDateTime } from "../../utils/formatters";

function _badgeForStatus(statusVal) {
  const s = (statusVal || "").toLowerCase();
  if (s === "ok" || s === "running" || s === "active") {
    return { label: statusVal === "running" ? "Running" : "Healthy", variant: "success" };
  }
  if (s === "paused" || s === "unconfigured" || s === "stopped") {
    return {
      label: s === "unconfigured" ? "Unconfigured" : "Paused",
      variant: "warning",
    };
  }
  return { label: "Degraded / Error", variant: "danger" };
}

export function SystemHealthGrid({
  systemStatus,
  monitoringSettings,
  isRefreshing = false,
  onRefreshStatus,
}) {
  const services = systemStatus?.services || {};

  const schedulerRunning = Boolean(monitoringSettings?.scheduler_running);
  const schedulerEnabled = Boolean(monitoringSettings?.enabled);
  const schedulerStatus = schedulerRunning
    ? "running"
    : schedulerEnabled
    ? "error"
    : "paused";
  const schedulerDetail = schedulerRunning
    ? `APScheduler active (every ${monitoringSettings?.interval_minutes ?? "—"} min, single-worker).`
    : schedulerEnabled
    ? "Scheduler enabled in settings but currently stopped."
    : "Automatic scheduler paused via Settings.";

  const cards = [
    {
      key: "backend",
      title: "FastAPI Backend",
      icon: Server,
      status: services.backend?.status || "error",
      detail: services.backend?.detail || "Backend health status unavailable.",
    },
    {
      key: "mysql",
      title: "MySQL 8 Database",
      icon: Database,
      status: services.mysql?.status || "error",
      detail: services.mysql?.detail || "MySQL connection check pending.",
    },
    {
      key: "groq",
      title: "Groq AI API",
      icon: Bot,
      status: services.groq?.status || "unconfigured",
      detail: services.groq?.detail || "Groq API status unavailable.",
    },
    {
      key: "hindsight",
      title: "Hindsight Cloud",
      icon: Brain,
      status: services.hindsight?.status || "unconfigured",
      detail: services.hindsight?.detail || "Hindsight Cloud check pending.",
    },
    {
      key: "scheduler",
      title: "Monitoring Scheduler",
      icon: Clock,
      status: monitoringSettings ? schedulerStatus : "paused",
      detail: monitoringSettings ? schedulerDetail : "Scheduler metadata loading...",
    },
    {
      key: "collector",
      title: "Data Collector",
      icon: Globe,
      status: services.collector?.status || "error",
      detail: services.collector?.detail || "Collector status unavailable.",
    },
  ];

  const overallOk =
    systemStatus?.overall_status === "ok" &&
    (!schedulerEnabled || schedulerRunning);

  return (
    <Card>
      <CardHeader className="border-b border-[#E6EAF0] pb-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#4F46E5]/20 bg-[#4F46E5]/10 text-[#4F46E5]">
              <Activity className="h-4 w-4" strokeWidth={1.75} />
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <CardTitle>Database &amp; Subsystem Health</CardTitle>
                <Badge variant={overallOk ? "success" : "warning"}>
                  {overallOk ? "All Core Systems Operational" : "Attention / Degraded"}
                </Badge>
              </div>
              <CardDescription>
                Live diagnostics via /api/system/status &amp; scheduler telemetry
                {systemStatus?.timestamp
                  ? ` · Checked ${formatDateTime(systemStatus.timestamp)}`
                  : ""}
              </CardDescription>
            </div>
          </div>

          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={onRefreshStatus}
            disabled={isRefreshing}
            className="shrink-0 whitespace-nowrap"
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${isRefreshing ? "animate-spin text-[#4F46E5]" : ""}`}
              strokeWidth={1.75}
            />
            {isRefreshing ? "Checking..." : "Refresh Status"}
          </Button>
        </div>
      </CardHeader>

      <CardContent className="grid grid-cols-1 gap-4 p-5 md:grid-cols-2 xl:grid-cols-3">
        {cards.map((item) => {
          const Icon = item.icon;
          const badge = _badgeForStatus(item.status);
          return (
            <div
              key={item.key}
              className="rounded-xl border border-[#E6EAF0] bg-[#F5F7FA] p-4"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Icon className="h-4 w-4 text-[#4F46E5]" strokeWidth={1.75} />
                  <span className="text-xs font-semibold text-[#172033]">
                    {item.title}
                  </span>
                </div>
                <Badge variant={badge.variant}>{badge.label}</Badge>
              </div>
              <p className="mt-2 text-xs leading-5 text-[#667085] break-words">
                {item.detail}
              </p>
            </div>
          );
        })}
      </CardContent>
    </Card>
  );
}
