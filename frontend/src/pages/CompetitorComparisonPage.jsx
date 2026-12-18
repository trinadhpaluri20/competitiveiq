import { useCallback, useEffect, useState } from "react";
import { Building2, ExternalLink, GitCompareArrows } from "lucide-react";
import { Link } from "react-router-dom";
import {
  ComparisonChartsSection,
  ComparisonMatrixTable,
  ComparisonObservationsGrid,
  ComparisonSelectorCard,
} from "../components/comparison";
import { HindsightTelemetryBanner } from "../components/stage5e";
import {
  Badge,
  Button,
  Card,
  CardSkeleton,
  EmptyState,
  PageHeader,
} from "../components/ui";
import { useWorkspace } from "../context/WorkspaceContext";
import { api } from "../services/api";
import {
  extractApiErrorMessage,
  formatDate,
  formatDateTime,
  toDateInputString,
} from "../utils/formatters";

export function CompetitorComparisonPage() {
  const { refreshTick } = useWorkspace();

  const [competitors, setCompetitors] = useState([]);
  const [selectedIds, setSelectedIds] = useState([]);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");

  const [comparison, setComparison] = useState(null);
  const [isLoadingCompetitors, setIsLoadingCompetitors] = useState(true);
  const [isComparing, setIsComparing] = useState(false);
  const [selectionError, setSelectionError] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setIsLoadingCompetitors(true);
    api
      .listCompetitors({ include_inactive: true })
      .then((rows) => {
        if (!active || !Array.isArray(rows)) {
          return;
        }
        setCompetitors(rows);
        setSelectedIds((prev) => {
          if (prev.length >= 2) {
            return prev;
          }
          const activeComps = rows.filter((c) => c.is_active);
          return (activeComps.length >= 2 ? activeComps : rows)
            .slice(0, 3)
            .map((c) => c.id);
        });
      })
      .catch((err) => {
        if (active) {
          setError(extractApiErrorMessage(err, "Unable to load competitors from backend."));
        }
      })
      .finally(() => {
        if (active) {
          setIsLoadingCompetitors(false);
        }
      });
    return () => {
      active = false;
    };
  }, [refreshTick]);

  const dateValidationError =
    startDate && endDate && startDate > endDate
      ? "Start date must be on or before end date."
      : "";

  function handleToggleCompetitor(id) {
    setSelectionError("");
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  function handleApplyPresetRange(presetKey) {
    if (presetKey === "all") {
      setStartDate("");
      setEndDate("");
      return;
    }
    const daysMap = { "7d": 7, "30d": 30, "90d": 90 };
    const days = daysMap[presetKey];
    if (!days) {
      return;
    }
    const end = new Date();
    const start = new Date(end.getTime() - days * 24 * 60 * 60 * 1000);
    setStartDate(toDateInputString(start));
    setEndDate(toDateInputString(end));
  }

  const handleGenerateComparison = useCallback(async () => {
    if (selectedIds.length < 2) {
      setSelectionError("Select at least two competitors to generate a comparison.");
      return;
    }
    if (dateValidationError) {
      return;
    }
    setSelectionError("");
    setError("");
    setIsComparing(true);
    try {
      const payload = {
        competitor_ids: selectedIds,
      };
      if (startDate) {
        payload.start_date = `${startDate}T00:00:00Z`;
      }
      if (endDate) {
        payload.end_date = `${endDate}T23:59:59Z`;
      }
      const data = await api.compareCompetitors(payload);
      setComparison(data);
    } catch (err) {
      setError(
        extractApiErrorMessage(err, "Unable to complete competitor comparison right now.")
      );
    } finally {
      setIsComparing(false);
    }
  }, [selectedIds, startDate, endDate, dateValidationError]);

  return (
    <div className="min-w-0 w-full space-y-6">
      <PageHeader
        title="Competitor Comparison"
        description="Side-by-side comparison of product launches, research, partnerships, pricing evidence, and strategic positioning."
        badge={
          comparison ? (
            <Badge variant="primary" className="tabular-nums">
              {comparison.competitors?.length || 0} Competitors Compared
            </Badge>
          ) : null
        }
      />

      {isLoadingCompetitors ? (
        <CardSkeleton lines={3} />
      ) : competitors.length < 2 ? (
        <EmptyState
          icon={Building2}
          title="At least two competitors required"
          description="Add another competitor organization so CompetitorIQ can perform side-by-side comparison."
          action={
            <Link to="/competitors">
              <Button variant="primary" size="sm">
                Manage Competitors
              </Button>
            </Link>
          }
        />
      ) : (
        <ComparisonSelectorCard
          competitors={competitors}
          selectedIds={selectedIds}
          startDate={startDate}
          endDate={endDate}
          dateValidationError={dateValidationError}
          selectionError={selectionError}
          isSubmitting={isComparing}
          onToggleCompetitor={handleToggleCompetitor}
          onStartDateChange={setStartDate}
          onEndDateChange={setEndDate}
          onApplyPresetRange={handleApplyPresetRange}
          onSubmit={handleGenerateComparison}
        />
      )}

      {error ? (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#B42318]/25 bg-[#B42318]/5 px-4 py-3 text-xs text-[#B42318]"
        >
          <span>{error}</span>
          <Button variant="secondary" size="sm" onClick={handleGenerateComparison}>
            Retry
          </Button>
        </div>
      ) : null}

      {isComparing ? (
        <div className="space-y-4">
          <CardSkeleton lines={4} />
          <CardSkeleton lines={6} />
        </div>
      ) : !comparison ? (
        !isLoadingCompetitors &&
        competitors.length >= 2 && (
          <EmptyState
            icon={GitCompareArrows}
            title="Select competitors and run comparison"
            description="CompetitorIQ will aggregate real MySQL events, retrieve historical context from Hindsight Cloud Recall & Reflect, and generate a grounded multi-dimension matrix without inventing scores or pricing."
            action={
              <Button variant="primary" size="md" onClick={handleGenerateComparison}>
                <GitCompareArrows className="h-4 w-4" strokeWidth={1.75} />
                Generate Comparison
              </Button>
            }
          />
        )
      ) : (
        <div className="min-w-0 space-y-6">
          <HindsightTelemetryBanner
            hindsight={comparison.hindsight}
            groqModel={comparison.groq_model}
            title="Comparison Hindsight Memory & Synthesis Provenance"
          />

          {/* Per-Competitor Factual Overview Cards */}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {comparison.competitors.map((comp) => (
              <Card key={comp.competitor_id} className="p-4">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <Link
                      to={`/competitors/${comp.competitor_id}`}
                      className="truncate text-sm font-semibold text-[#172033] hover:text-[#4F46E5]"
                    >
                      {comp.name}
                    </Link>
                    <p className="text-xs text-[#667085]">
                      {comp.industry || "Technology"}
                    </p>
                  </div>
                  <Badge variant={comp.is_active ? "success" : "neutral"}>
                    {comp.is_active ? "Active" : "Archived"}
                  </Badge>
                </div>

                <dl className="mt-3 grid grid-cols-3 gap-2 border-t border-[#E6EAF0] pt-3 text-xs">
                  <div>
                    <dt className="text-[11px] text-[#667085]">Events</dt>
                    <dd className="mt-0.5 text-base font-semibold text-[#172033] tabular-nums">
                      {comp.total_events}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11px] text-[#667085]">High Impact</dt>
                    <dd className="mt-0.5 text-base font-semibold text-[#172033] tabular-nums">
                      {comp.high_importance_count}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-[11px] text-[#667085]">Announcements</dt>
                    <dd className="mt-0.5 text-base font-semibold text-[#172033] tabular-nums">
                      {comp.total_collected_announcements}
                    </dd>
                  </div>
                </dl>

                <div className="mt-3 flex items-center justify-between border-t border-[#E6EAF0] pt-2.5 text-[11px] text-[#667085] tabular-nums">
                  <span>
                    Span: {formatDate(comp.earliest_event_date, "—")} –{" "}
                    {formatDate(comp.latest_event_date, "—")}
                  </span>
                  {comp.website_url ? (
                    <a
                      href={comp.website_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 font-medium text-[#4F46E5] hover:underline"
                    >
                      Site
                      <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                    </a>
                  ) : null}
                </div>
              </Card>
            ))}
          </div>

          <ComparisonChartsSection
            competitors={comparison.competitors}
            timeline={comparison.activity_timeline}
          />

          <ComparisonMatrixTable
            dimensions={comparison.dimensions}
            competitors={comparison.competitors}
          />

          <ComparisonObservationsGrid comparison={comparison} />

          <p className="text-right text-[11px] text-[#667085] tabular-nums">
            Comparison generated: {formatDateTime(comparison.generated_at)}
          </p>
        </div>
      )}
    </div>
  );
}
