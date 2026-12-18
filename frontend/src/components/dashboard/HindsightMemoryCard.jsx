import { CheckCircle2, Clock, Database, History } from "lucide-react";
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../ui";
import { formatDateTime } from "../../utils/formatters";

export function HindsightMemoryCard({ hindsightSummary, systemStatus, monitoringStatus }) {
  const hsService = systemStatus?.services?.hindsight;
  const bankId = hindsightSummary?.bank_id || "competitoriq-intel";
  const retainedDocs =
    hindsightSummary?.retained_documents ?? monitoringStatus?.hindsight_retained_events ?? 0;
  const dedupCount = hindsightSummary?.deduplicated_events ?? 0;
  const failedCount =
    hindsightSummary?.failed_retentions ?? monitoringStatus?.hindsight_failed_events ?? 0;
  const historicalAvailable =
    hindsightSummary?.historical_memory_available ?? retainedDocs > 0;
  const lastRetainedAt = hindsightSummary?.last_retained_at || null;

  let bankBadge = { label: "Checking", variant: "neutral" };
  if (hsService?.status === "ok") {
    bankBadge = { label: "Connected", variant: "success" };
  } else if (hsService?.status === "unconfigured") {
    bankBadge = { label: "Unconfigured", variant: "warning" };
  } else if (hsService?.status === "error") {
    bankBadge = { label: "Degraded", variant: "warning" };
  }

  let recallStatusLabel = "Pending status check";
  if (hsService?.status === "ok") {
    recallStatusLabel = "Ready via Hindsight Cloud API";
  } else if (hsService?.status === "error") {
    recallStatusLabel = "Unavailable (service error)";
  } else if (hsService?.status === "unconfigured") {
    recallStatusLabel = "API key not configured";
  }

  return (
    <Card className="h-full border-[#4F46E5]/20">
      <CardHeader className="flex-row items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            <Database className="h-4 w-4 text-[#4F46E5]" strokeWidth={1.75} />
            <CardTitle>Hindsight Memory Intelligence</CardTitle>
          </div>
          <CardDescription className="mt-1">
            Persistent long-term competitor memory bank and retention state
          </CardDescription>
        </div>
        <Badge variant={bankBadge.variant}>{bankBadge.label}</Badge>
      </CardHeader>

      <CardContent className="space-y-4">
        <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-3.5 py-2.5">
          <div className="flex items-center justify-between text-xs">
            <span className="font-medium text-[#667085]">Persistent Bank ID</span>
            <span className="font-mono font-semibold text-[#172033]">{bankId}</span>
          </div>
          {hsService?.detail ? (
            <p className="mt-1.5 text-[11px] leading-4 text-[#667085]">{hsService.detail}</p>
          ) : null}
        </div>

        <dl className="grid grid-cols-2 gap-3">
          <div className="rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] p-3">
            <dt className="text-[11px] font-medium text-[#667085]">Retained Documents</dt>
            <dd className="mt-1 text-xl font-bold text-[#172033] tabular-nums">
              {retainedDocs}
            </dd>
            <dd className="mt-0.5 text-[11px] text-[#667085] tabular-nums">
              {dedupCount} deduplicated · {failedCount} failed
            </dd>
          </div>

          <div className="rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] p-3">
            <dt className="text-[11px] font-medium text-[#667085]">Historical Memory</dt>
            <dd className="mt-1 flex items-center gap-1.5 text-sm font-semibold text-[#172033]">
              <History
                className={`h-4 w-4 ${historicalAvailable ? "text-[#16A37A]" : "text-[#667085]"}`}
                strokeWidth={1.75}
              />
              {historicalAvailable ? "Available" : "Empty"}
            </dd>
            <dd className="mt-1 text-[11px] text-[#667085]">
              {historicalAvailable
                ? "Verified memories stored in bank"
                : "Retain events to populate"}
            </dd>
          </div>
        </dl>

        <div className="space-y-2 border-t border-[#E6EAF0] pt-3 text-xs">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-[#667085]">
              <CheckCircle2 className="h-3.5 w-3.5 text-[#16A37A]" strokeWidth={1.75} />
              Recall Status
            </span>
            <span className="text-right font-medium text-[#172033]">{recallStatusLabel}</span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-[#667085]">
              <Clock className="h-3.5 w-3.5 text-[#667085]" strokeWidth={1.75} />
              Last Successful Retain
            </span>
            <span className="text-right font-medium text-[#172033] tabular-nums">
              {formatDateTime(lastRetainedAt, "Not yet recorded")}
            </span>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
