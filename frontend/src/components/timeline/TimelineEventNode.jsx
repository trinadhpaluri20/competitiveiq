import { useState } from "react";
import {
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  ExternalLink,
  Link2,
  Sparkles,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../../services/api";
import { SupportingEventsList } from "../stage5e";
import { Badge, Card } from "../ui";
import {
  extractApiErrorMessage,
  formatCategoryLabel,
  formatDate,
  formatDateTime,
  getHindsightStatusMeta,
  getHostname,
  getImportanceMeta,
} from "../../utils/formatters";

export function TimelineEventNode({ event }) {
  const [connectionsOpen, setConnectionsOpen] = useState(false);
  const [isLoadingConn, setIsLoadingConn] = useState(false);
  const [connData, setConnData] = useState(null);
  const [connError, setConnError] = useState("");

  const importanceMeta = getImportanceMeta(event.importance);
  const hindsightMeta = getHindsightStatusMeta(event.hindsight_status);

  const nodeDotColor =
    event.importance === "high"
      ? "border-[#D99525] bg-[#D99525]"
      : event.importance === "medium"
      ? "border-[#4F46E5] bg-[#4F46E5]"
      : "border-[#667085] bg-[#FFFFFF]";

  async function handleToggleConnections() {
    if (connectionsOpen) {
      setConnectionsOpen(false);
      return;
    }
    setConnectionsOpen(true);
    if (connData) {
      return;
    }
    setIsLoadingConn(true);
    setConnError("");
    try {
      const res = await api.getTimelineEventConnections(event.id);
      setConnData(res);
    } catch (err) {
      setConnError(
        extractApiErrorMessage(err, "Unable to query Hindsight Recall connections.")
      );
    } finally {
      setIsLoadingConn(false);
    }
  }

  return (
    <div className="relative pl-7 sm:pl-9">
      {/* Vertical Timeline Spine */}
      <span
        aria-hidden="true"
        className="absolute top-2 bottom-0 left-[7px] w-px bg-[#E6EAF0] sm:left-[9px]"
      />
      {/* Node Dot */}
      <span
        aria-hidden="true"
        className={`absolute top-5 left-0 h-4 w-4 rounded-full border-2 ring-4 ring-[#F5F7FA] sm:left-[2px] ${nodeDotColor}`}
      />

      <Card className="p-5 transition-colors hover:border-[#4F46E5]/30">
        <div className="space-y-3.5">
          {/* Top Metadata */}
          <div className="flex flex-col gap-2 lg:flex-row lg:items-start lg:justify-between">
            <div className="flex flex-wrap items-center gap-2">
              <Link
                to={`/competitors/${event.competitor_id}`}
                className="inline-flex items-center rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-2.5 py-0.5 text-xs font-semibold text-[#172033] hover:border-[#4F46E5]/40 hover:text-[#4F46E5]"
              >
                {event.competitor_name}
              </Link>
              <Badge variant="primary">{formatCategoryLabel(event.category)}</Badge>
              <Badge variant={importanceMeta.variant}>
                {importanceMeta.label} Importance
              </Badge>
              <Badge variant={hindsightMeta.variant}>
                <Brain className="h-3 w-3" strokeWidth={1.75} />
                {hindsightMeta.label}
              </Badge>
            </div>

            {/* Strictly Distinguished Dates */}
            <div className="flex flex-wrap items-center gap-2 text-[11px] text-[#667085] tabular-nums">
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3 w-3" strokeWidth={1.75} />
                Published:{" "}
                <strong className="font-medium text-[#172033]">
                  {event.published_at
                    ? formatDateTime(event.published_at)
                    : "Not specified in source"}
                </strong>
              </span>
              <span aria-hidden="true">·</span>
              <span>Collected: {formatDateTime(event.collected_at)}</span>
            </div>
          </div>

          {/* Title & Description */}
          <div>
            <h3 className="text-base font-semibold leading-6 text-[#172033]">
              {event.title}
            </h3>
            <p className="mt-1 text-sm leading-6 text-[#667085]">{event.summary}</p>
          </div>

          {/* Factual Evidence vs AI Interpretation */}
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-[#172033]">
                <CheckCircle2 className="h-3.5 w-3.5 text-[#16A37A]" strokeWidth={1.75} />
                <span>Verified Facts (Original Announcement)</span>
              </div>
              {event.verified_facts?.length > 0 ? (
                <ul className="mt-2 list-disc space-y-1 pl-4 leading-5 text-[#172033]">
                  {event.verified_facts.slice(0, 3).map((fact, idx) => (
                    <li key={idx}>{fact}</li>
                  ))}
                </ul>
              ) : (
                <p className="mt-2 leading-5 text-[#667085]">
                  {event.description}
                </p>
              )}
            </div>

            <div className="rounded-lg border border-[#4F46E5]/20 bg-[#4F46E5]/[0.03] p-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-semibold text-[#172033]">
                  <Sparkles className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
                  <span>AI Strategic Observation</span>
                </div>
                <Badge variant="primary" className="text-[10px]">
                  AI Interpretation
                </Badge>
              </div>
              <p className="mt-2 leading-5 text-[#172033]">
                {event.business_significance}
              </p>
              {event.potential_competitive_impact ? (
                <p className="mt-1.5 text-[11px] leading-4 text-[#667085]">
                  Potential impact: {event.potential_competitive_impact}
                </p>
              ) : null}
            </div>
          </div>

          {/* Pre-matched batch memory chips if present */}
          {event.matched_memories && event.matched_memories.length > 0 ? (
            <div className="flex flex-wrap items-center gap-2 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 py-2 text-[11px] text-[#667085]">
              <Brain className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
              <span className="font-medium text-[#172033]">
                Hindsight Memory Match ({event.matched_memories.length}):
              </span>
              <span className="line-clamp-1">{event.matched_memories[0].text}</span>
            </div>
          ) : null}

          {/* Footer: Source URL, Hindsight Doc ID & Inspect Connections */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E6EAF0] pt-3 text-xs">
            <div className="flex flex-wrap items-center gap-3">
              <a
                href={event.source_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 font-medium text-[#4F46E5] hover:underline"
              >
                <span>Original Source ({getHostname(event.source_url)})</span>
                <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} />
              </a>

              {event.hindsight_document_id ? (
                <span className="text-[11px] text-[#667085]">
                  Doc ID: <code className="text-[#172033]">{event.hindsight_document_id}</code>
                </span>
              ) : null}
            </div>

            <button
              type="button"
              onClick={handleToggleConnections}
              className="inline-flex items-center gap-1.5 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-3 py-1.5 text-xs font-medium text-[#172033] hover:border-[#4F46E5]/40 hover:bg-[#FFFFFF] cursor-pointer"
            >
              <Link2 className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
              <span>
                {connectionsOpen
                  ? "Hide Hindsight Memory Links"
                  : "Inspect Hindsight Memory Links"}
              </span>
              {connectionsOpen ? (
                <ChevronUp className="h-3.5 w-3.5" strokeWidth={1.75} />
              ) : (
                <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} />
              )}
            </button>
          </div>

          {/* Expandable Hindsight Recall Drawer */}
          {connectionsOpen ? (
            <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-4 text-xs">
              {isLoadingConn ? (
                <p className="text-[#667085]">
                  Querying Hindsight Cloud Recall ({event.hindsight_bank_id}) for related historical memories...
                </p>
              ) : connError ? (
                <p className="text-[#B42318]">{connError}</p>
              ) : connData ? (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-[#172033]">
                      Hindsight Recall Connections (Bank: {connData.hindsight_bank_id})
                    </span>
                    <Badge variant={connData.recall_success ? "success" : "warning"}>
                      {connData.recall_success ? "Recall Succeeded" : "Recall Degraded"}
                    </Badge>
                  </div>

                  {!connData.recall_success && connData.recall_error ? (
                    <p className="text-[#D99525]">Recall error: {connData.recall_error}</p>
                  ) : null}

                  {connData.related_historical_memories?.length > 0 ? (
                    <div className="space-y-2">
                      <p className="text-[11px] font-semibold text-[#667085] uppercase tracking-wide">
                        Recalled Historical Context ({connData.related_historical_memories.length})
                      </p>
                      {connData.related_historical_memories.map((mem, idx) => (
                        <div
                          key={mem.memory_id || idx}
                          className="rounded-md border border-[#E6EAF0] bg-[#FFFFFF] p-2.5"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#667085]">
                            <span className="font-semibold text-[#172033]">
                              {mem.competitor || "Hindsight Memory"}{" "}
                              {mem.document_id ? `· ${mem.document_id}` : ""}
                            </span>
                            {mem.occurred_start ? (
                              <span className="tabular-nums">
                                Occurred: {formatDate(mem.occurred_start)}
                              </span>
                            ) : null}
                          </div>
                          <p className="mt-1 leading-5 text-[#172033]">{mem.text}</p>
                          {mem.source_url ? (
                            <a
                              href={mem.source_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="mt-1 inline-flex items-center gap-1 text-[11px] font-medium text-[#4F46E5] hover:underline"
                            >
                              {getHostname(mem.source_url)}
                              <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                            </a>
                          ) : null}
                        </div>
                      ))}
                    </div>
                  ) : (
                    <p className="text-[#667085]">
                      No separate related historical memories were returned by Hindsight Recall for this event.
                    </p>
                  )}

                  {connData.related_db_events?.length > 0 ? (
                    <div className="space-y-1.5 border-t border-[#E6EAF0] pt-2.5">
                      <p className="text-[11px] font-semibold text-[#667085] uppercase tracking-wide">
                        Linked MySQL Historical Events ({connData.related_db_events.length})
                      </p>
                      <SupportingEventsList events={connData.related_db_events} compact />
                    </div>
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
      </Card>
    </div>
  );
}
