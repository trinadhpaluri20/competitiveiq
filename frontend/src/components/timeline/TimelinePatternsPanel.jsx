import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertTriangle,
  ChevronDown,
  ChevronUp,
  Copy,
  Layers,
  Repeat2,
  TrendingUp,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../../services/api";
import { SupportingEventsList } from "../stage5e";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, EmptyState } from "../ui";
import { extractApiErrorMessage, formatCategoryLabel, formatDate } from "../../utils/formatters";

const TABS = [
  { key: "strategies", label: "Repeated Strategies", icon: Repeat2 },
  { key: "trends", label: "Emerging Trends", icon: TrendingUp },
  { key: "changes", label: "Behavioural Changes", icon: Activity },
  { key: "duplicates", label: "Probable Duplicates", icon: Copy },
];

function _qualityBadgeVariant(value) {
  switch ((value || "").toLowerCase()) {
    case "strong":
    case "detected":
      return "success";
    case "moderate":
    case "early_signal":
    case "no_significant_change":
      return "primary";
    case "insufficient_data":
    case "weak":
      return "warning";
    default:
      return "neutral";
  }
}

function _formatStatusLabel(value) {
  switch ((value || "").toLowerCase()) {
    case "insufficient_data":
      return "Insufficient Data";
    case "no_significant_change":
      return "No Significant Change";
    case "early_signal":
      return "Early Signal";
    case "detected":
      return "Shift Detected";
    default:
      return formatCategoryLabel(value);
  }
}

export function TimelinePatternsPanel({
  competitorId = "",
  startDate = "",
  endDate = "",
  refreshTick = 0,
}) {
  const [activeTab, setActiveTab] = useState("strategies");
  const [windowDays, setWindowDays] = useState(14);
  const [includeDuplicates, setIncludeDuplicates] = useState(false);
  const [expanded, setExpanded] = useState(true);
  const [expandedEvidenceIds, setExpandedEvidenceIds] = useState({});

  const [data, setData] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  const dateInvalid = Boolean(startDate && endDate && startDate > endDate);

  const fetchPatterns = useCallback(async () => {
    if (dateInvalid) {
      return;
    }
    setIsLoading(true);
    setError("");
    try {
      const params = {
        window_days: windowDays,
        min_occurrences: 2,
        include_duplicates: includeDuplicates,
        include_memory_context: false,
      };
      if (competitorId) {
        params.competitor_id = Number(competitorId);
      }
      if (startDate) {
        params.start_date = `${startDate}T00:00:00Z`;
      }
      if (endDate) {
        params.end_date = `${endDate}T23:59:59Z`;
      }
      const res = await api.getTimelinePatterns(params);
      setData(res);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Unable to compute historical patterns."));
    } finally {
      setIsLoading(false);
    }
  }, [competitorId, startDate, endDate, windowDays, includeDuplicates, dateInvalid]);

  useEffect(() => {
    fetchPatterns();
  }, [fetchPatterns, refreshTick]);

  function toggleEvidence(id) {
    setExpandedEvidenceIds((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  const meta = data?.evidence_metadata;
  const strategies = data?.repeated_strategies || [];
  const trends = data?.emerging_trends || [];
  const changes = data?.behavioural_changes || [];
  const duplicates = data?.probable_duplicate_groups || [];

  const countsByTab = {
    strategies: strategies.length,
    trends: trends.length,
    changes: changes.length,
    duplicates: duplicates.length,
  };

  return (
    <Card>
      <CardHeader className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <Layers className="h-4 w-4 text-[#4F46E5]" strokeWidth={1.75} />
            <CardTitle>Historical Intelligence Patterns</CardTitle>
            <Badge variant="neutral" className="text-[10px]">
              Deterministic · Zero LLM
            </Badge>
            {data?.status === "insufficient_data" ? (
              <Badge variant="warning" className="text-[10px]">
                Limited Sample
              </Badge>
            ) : null}
          </div>
          <CardDescription>
            Recurring strategies, cross-competitor themes, behavioural window comparisons, and probable cross-source duplicates derived directly from stored events.
          </CardDescription>
        </div>

        <div className="flex flex-wrap items-center gap-2 lg:shrink-0 lg:flex-nowrap">
          <label htmlFor="pattern-window-days" className="sr-only">
            Behavioural comparison window
          </label>
          <select
            id="pattern-window-days"
            value={windowDays}
            onChange={(e) => setWindowDays(Number(e.target.value))}
            className="h-8 shrink-0 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs font-medium text-[#172033] focus:border-[#4F46E5] focus:outline-none"
          >
            <option value={7}>7d Window</option>
            <option value={14}>14d Window</option>
            <option value={30}>30d Window</option>
          </select>

          <label className="inline-flex h-8 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-2.5 text-xs text-[#172033] cursor-pointer">
            <input
              type="checkbox"
              checked={includeDuplicates}
              onChange={(e) => setIncludeDuplicates(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-[#E6EAF0] text-[#4F46E5] focus:ring-[#4F46E5]"
            />
            <span>Include duplicates</span>
          </label>

          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            className="inline-flex h-8 shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs font-medium text-[#172033] hover:bg-[#F5F7FA] cursor-pointer"
          >
            {expanded ? (
              <>
                Collapse
                <ChevronUp className="h-3.5 w-3.5" strokeWidth={1.75} />
              </>
            ) : (
              <>
                Expand
                <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} />
              </>
            )}
          </button>
        </div>
      </CardHeader>

      {expanded ? (
        <CardContent className="space-y-4">
          {meta ? (
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-3.5 py-2 text-[11px] text-[#667085] tabular-nums">
              <span>
                Evaluated: <strong className="text-[#172033]">{meta.total_events_evaluated}</strong> events
              </span>
              <span>
                {meta.include_duplicates ? "Counted (incl. dups):" : "Deduplicated:"}{" "}
                <strong className="text-[#172033]">{meta.deduplicated_events_count}</strong>
              </span>
              <span>
                Probable duplicates:{" "}
                <strong className="text-[#172033]">{meta.probable_duplicate_events_count}</strong>
              </span>
              <span>
                Thin teasers: <strong className="text-[#172033]">{meta.thin_content_events_count}</strong>
              </span>
              <span>
                Span: <strong className="text-[#172033]">{meta.date_span_days}d</strong>
              </span>
            </div>
          ) : null}

          {meta?.warnings?.length > 0 ? (
            <div className="flex items-start gap-2 rounded-lg border border-[#D99525]/25 bg-[#D99525]/10 px-3 py-2 text-xs text-[#172033]">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#D99525]" strokeWidth={1.75} />
              <div className="space-y-0.5">
                {meta.warnings.map((w, idx) => (
                  <p key={idx}>{w}</p>
                ))}
              </div>
            </div>
          ) : null}

          {/* Tabs */}
          <div className="flex flex-wrap gap-1.5 border-b border-[#E6EAF0] pb-2">
            {TABS.map((tab) => {
              const Icon = tab.icon;
              const active = activeTab === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  onClick={() => setActiveTab(tab.key)}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                    active
                      ? "bg-[#4F46E5] text-[#FFFFFF]"
                      : "bg-[#F5F7FA] text-[#667085] hover:bg-[#FFFFFF] hover:text-[#172033] border border-[#E6EAF0]"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" strokeWidth={1.75} />
                  <span>{tab.label}</span>
                  <span
                    className={`rounded-full px-1.5 py-0.5 text-[10px] tabular-nums ${
                      active ? "bg-[#FFFFFF]/20 text-[#FFFFFF]" : "bg-[#E6EAF0] text-[#172033]"
                    }`}
                  >
                    {countsByTab[tab.key]}
                  </span>
                </button>
              );
            })}
          </div>

          {isLoading ? (
            <p className="py-4 text-xs text-[#667085]">Analyzing stored historical events deterministically...</p>
          ) : error ? (
            <p role="alert" className="text-xs text-[#B42318]">
              {error}
            </p>
          ) : activeTab === "strategies" ? (
            strategies.length === 0 ? (
              <EmptyState
                icon={Repeat2}
                title="No repeated strategies meet evidence threshold"
                description="At least 2 deduplicated events in the same category or theme are required before a pattern is reported."
              />
            ) : (
              <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                {strategies.map((st) => {
                  const isOpen = Boolean(expandedEvidenceIds[st.pattern_id]);
                  return (
                    <div
                      key={st.pattern_id}
                      className="rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] p-4 space-y-2.5"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Link
                              to={`/competitors/${st.competitor_id}`}
                              className="text-xs font-semibold text-[#172033] hover:text-[#4F46E5]"
                            >
                              {st.competitor_name}
                            </Link>
                            <Badge variant={_qualityBadgeVariant(st.evidence_quality)} className="text-[10px]">
                              {formatCategoryLabel(st.evidence_quality)} Evidence
                            </Badge>
                          </div>
                          <h4 className="text-sm font-semibold text-[#172033]">{st.label}</h4>
                        </div>
                        <div className="text-right text-[11px] text-[#667085] tabular-nums">
                          <p className="font-semibold text-[#172033]">{st.event_count} events</p>
                          <p>
                            {st.distinct_dates_count}d
                            {st.avg_gap_days != null ? ` · avg ${st.avg_gap_days}d` : ""}
                          </p>
                        </div>
                      </div>

                      <p className="text-xs leading-5 text-[#667085]">{st.rationale}</p>

                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E6EAF0] pt-2 text-[11px] text-[#667085] tabular-nums">
                        <span>
                          {formatDate(st.first_seen_at)} – {formatDate(st.last_seen_at)}
                        </span>
                        <button
                          type="button"
                          onClick={() => toggleEvidence(st.pattern_id)}
                          className="font-medium text-[#4F46E5] hover:underline cursor-pointer"
                        >
                          {isOpen
                            ? "Hide Supporting Events"
                            : `View Evidence (${st.supporting_event_ids.length})`}
                        </button>
                      </div>
                      {isOpen ? (
                        <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-2.5">
                          <SupportingEventsList events={st.supporting_events} compact />
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )
          ) : activeTab === "trends" ? (
            trends.length === 0 ? (
              <EmptyState
                icon={TrendingUp}
                title="No emerging cross-competitor trends detected"
                description="Cross-competitor trends require the same verified theme across 2 or more distinct competitors."
              />
            ) : (
              <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                {trends.map((tr) => {
                  const isOpen = Boolean(expandedEvidenceIds[tr.trend_id]);
                  return (
                    <div
                      key={tr.trend_id}
                      className="rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] p-4 space-y-2.5"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge variant={_qualityBadgeVariant(tr.strength)} className="text-[10px]">
                              {_formatStatusLabel(tr.strength)}
                            </Badge>
                            <Badge variant="neutral" className="text-[10px]">
                              {tr.distinct_competitors_count} Competitors
                            </Badge>
                          </div>
                          <h4 className="text-sm font-semibold text-[#172033]">{tr.topic}</h4>
                        </div>
                        <span className="text-xs font-semibold text-[#172033] tabular-nums">
                          {tr.event_count} events
                        </span>
                      </div>

                      <div className="flex flex-wrap gap-1.5">
                        {tr.competitors_involved.map((name) => (
                          <span
                            key={name}
                            className="rounded-md border border-[#E6EAF0] bg-[#F5F7FA] px-2 py-0.5 text-[11px] font-medium text-[#172033]"
                          >
                            {name}
                          </span>
                        ))}
                      </div>

                      <p className="text-xs leading-5 text-[#667085]">{tr.rationale}</p>

                      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E6EAF0] pt-2 text-[11px] text-[#667085] tabular-nums">
                        <span>
                          {formatDate(tr.first_seen_at)} – {formatDate(tr.last_seen_at)}
                        </span>
                        <button
                          type="button"
                          onClick={() => toggleEvidence(tr.trend_id)}
                          className="font-medium text-[#4F46E5] hover:underline cursor-pointer"
                        >
                          {isOpen
                            ? "Hide Supporting Events"
                            : `View Evidence (${tr.supporting_event_ids.length})`}
                        </button>
                      </div>
                      {isOpen ? (
                        <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-2.5">
                          <SupportingEventsList events={tr.supporting_events} compact />
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            )
          ) : activeTab === "changes" ? (
            changes.length === 0 ? (
              <EmptyState
                icon={Activity}
                title="No behavioural change comparisons available"
                description="Store competitor events across baseline and current windows to evaluate activity shifts."
              />
            ) : (
              <div className="grid grid-cols-1 gap-3 lg:grid-cols-3">
                {changes.map((bc) => {
                  const shareEntries = Object.entries(bc.category_share_changes || {}).filter(
                    ([, val]) => val !== 0
                  );
                  return (
                    <div
                      key={bc.competitor_id}
                      className="rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] p-4 space-y-2.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <Link
                          to={`/competitors/${bc.competitor_id}`}
                          className="text-sm font-semibold text-[#172033] hover:text-[#4F46E5]"
                        >
                          {bc.competitor_name}
                        </Link>
                        <Badge variant={_qualityBadgeVariant(bc.status)} className="text-[10px]">
                          {_formatStatusLabel(bc.status)}
                        </Badge>
                      </div>

                      <dl className="grid grid-cols-3 gap-2 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-2.5 text-xs tabular-nums">
                        <div>
                          <dt className="text-[10px] text-[#667085]">Baseline</dt>
                          <dd className="font-semibold text-[#172033]">{bc.baseline_count}</dd>
                        </div>
                        <div>
                          <dt className="text-[10px] text-[#667085]">Current</dt>
                          <dd className="font-semibold text-[#172033]">{bc.current_count}</dd>
                        </div>
                        <div>
                          <dt className="text-[10px] text-[#667085]">Delta</dt>
                          <dd className="font-semibold text-[#172033]">
                            {bc.delta_count >= 0 ? `+${bc.delta_count}` : bc.delta_count}
                          </dd>
                        </div>
                      </dl>

                      <p className="text-xs leading-5 text-[#667085]">{bc.summary}</p>

                      {bc.status !== "insufficient_data" && shareEntries.length > 0 ? (
                        <div className="flex flex-wrap gap-1.5 border-t border-[#E6EAF0] pt-2">
                          {shareEntries.slice(0, 4).map(([cat, pp]) => (
                            <span
                              key={cat}
                              className="rounded-md border border-[#E6EAF0] bg-[#F5F7FA] px-2 py-0.5 text-[10px] text-[#172033] tabular-nums"
                            >
                              {formatCategoryLabel(cat)}: {pp > 0 ? `+${pp}` : pp} pp
                            </span>
                          ))}
                        </div>
                      ) : null}

                      <p className="text-[10px] text-[#667085] tabular-nums">
                        Baseline {formatDate(bc.baseline_window_start)}–{formatDate(bc.baseline_window_end)} · Current {formatDate(bc.current_window_start)}–{formatDate(bc.current_window_end)}
                      </p>
                    </div>
                  );
                })}
              </div>
            )
          ) : duplicates.length === 0 ? (
            <EmptyState
              icon={Copy}
              title="No probable cross-source duplicates detected"
              description="Separate release-note entries with distinct URL fragments (such as changelog sections) are preserved as distinct events."
            />
          ) : (
            <div className="space-y-3">
              {duplicates.map((grp) => (
                <div
                  key={grp.group_id}
                  className="rounded-xl border border-[#D99525]/25 bg-[#D99525]/[0.04] p-4 space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="warning" className="text-[10px]">
                        Probable Duplicate ({grp.confidence})
                      </Badge>
                      <span className="text-xs font-semibold text-[#172033]">
                        {grp.competitor_name} · Canonical Event #{grp.canonical_event_id}
                      </span>
                    </div>
                    <span className="text-[11px] text-[#667085] tabular-nums">
                      Duplicate IDs: {grp.duplicate_event_ids.map((id) => `#${id}`).join(", ")} · Span {grp.date_span_days}d
                    </span>
                  </div>
                  <p className="text-xs text-[#667085]">{grp.rationale} Original records are preserved and never auto-deleted.</p>
                  <SupportingEventsList events={grp.supporting_events} compact />
                </div>
              ))}
            </div>
          )}
        </CardContent>
      ) : null}
    </Card>
  );
}
