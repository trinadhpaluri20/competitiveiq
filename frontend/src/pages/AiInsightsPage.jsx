import { useCallback, useEffect, useState } from "react";
import { Lightbulb, RefreshCw, Sparkles } from "lucide-react";
import { InsightCard, InsightsFiltersBar } from "../components/insights";
import { HindsightTelemetryBanner } from "../components/stage5e";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardSkeleton,
  EmptyState,
  PageHeader,
} from "../components/ui";
import { useWorkspace } from "../context/WorkspaceContext";
import { api } from "../services/api";
import {
  extractApiErrorMessage,
  formatDateTime,
  toDateInputString,
} from "../utils/formatters";

export function AiInsightsPage() {
  const { refreshTick } = useWorkspace();

  const [competitors, setCompetitors] = useState([]);
  const [competitorId, setCompetitorId] = useState("");
  const [category, setCategory] = useState("");
  const [confidence, setConfidence] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [focusQuery, setFocusQuery] = useState("");

  const [analysis, setAnalysis] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [error, setError] = useState("");
  const [analyzeError, setAnalyzeError] = useState("");

  useEffect(() => {
    const handle = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
    }, 250);
    return () => window.clearTimeout(handle);
  }, [searchInput]);

  useEffect(() => {
    let active = true;
    api
      .listCompetitors({ include_inactive: false })
      .then((rows) => {
        if (active && Array.isArray(rows)) {
          setCompetitors(rows);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [refreshTick]);

  const dateValidationError =
    startDate && endDate && startDate > endDate
      ? "Start date must be on or before end date."
      : "";

  const fetchStoredInsights = useCallback(async () => {
    if (dateValidationError) {
      return;
    }
    setIsLoading(true);
    setError("");
    try {
      const params = {};
      if (competitorId) {
        params.competitor_id = Number(competitorId);
      }
      if (category) {
        params.category = category;
      }
      if (confidence) {
        params.confidence = confidence;
      }
      if (startDate) {
        params.start_date = `${startDate}T00:00:00Z`;
      }
      if (endDate) {
        params.end_date = `${endDate}T23:59:59Z`;
      }
      if (debouncedSearch) {
        params.search = debouncedSearch;
      }
      const data = await api.getInsights(params);
      setAnalysis(data);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Unable to load AI insights."));
    } finally {
      setIsLoading(false);
    }
  }, [
    competitorId,
    category,
    confidence,
    startDate,
    endDate,
    debouncedSearch,
    dateValidationError,
  ]);

  useEffect(() => {
    fetchStoredInsights();
  }, [fetchStoredInsights, refreshTick]);

  async function handleRunAnalysis() {
    if (dateValidationError) {
      return;
    }
    setIsAnalyzing(true);
    setAnalyzeError("");
    try {
      const payload = {};
      if (competitorId) {
        payload.competitor_id = Number(competitorId);
      }
      if (startDate) {
        payload.start_date = `${startDate}T00:00:00Z`;
      }
      if (endDate) {
        payload.end_date = `${endDate}T23:59:59Z`;
      }
      if (focusQuery.trim()) {
        payload.focus_query = focusQuery.trim();
      }
      await api.analyzeInsights(payload);
      await fetchStoredInsights();
    } catch (err) {
      setAnalyzeError(
        extractApiErrorMessage(
          err,
          "Unable to synthesize insights via Hindsight and Groq right now."
        )
      );
    } finally {
      setIsAnalyzing(false);
    }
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

  function handleClearFilters() {
    setCompetitorId("");
    setCategory("");
    setConfidence("");
    setStartDate("");
    setEndDate("");
    setSearchInput("");
    setDebouncedSearch("");
  }

  const hasActiveFilters = Boolean(
    competitorId || category || confidence || startDate || endDate || searchInput.trim()
  );
  const insightsList = analysis?.insights || [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="AI Insights"
        description="Strategic patterns, market trends, opportunities, and competitive risks grounded in MySQL evidence and Hindsight memory."
        badge={
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="primary" className="tabular-nums">
              {analysis?.total ?? 0} Insights
            </Badge>
            {analysis?.available_events_in_db != null ? (
              <Badge variant="neutral" className="tabular-nums">
                {analysis.available_events_in_db} DB Events Available
              </Badge>
            ) : null}
          </div>
        }
        actions={
          <>
            <Button
              variant="secondary"
              size="md"
              onClick={fetchStoredInsights}
              disabled={isLoading || isAnalyzing}
            >
              <RefreshCw
                className={`h-4 w-4 ${isLoading ? "animate-spin" : ""}`}
                strokeWidth={1.75}
              />
              Reload
            </Button>
            <Button
              variant="primary"
              size="md"
              onClick={handleRunAnalysis}
              disabled={isAnalyzing || Boolean(dateValidationError)}
            >
              <Sparkles
                className={`h-4 w-4 ${isAnalyzing ? "animate-pulse" : ""}`}
                strokeWidth={1.75}
              />
              {isAnalyzing
                ? "Analyzing via Hindsight..."
                : analysis?.has_analysis
                ? "Refresh Analysis"
                : "Generate AI Insights"}
            </Button>
          </>
        }
      />

      {/* Optional Focus Prompt Bar for New Analysis */}
      <Card>
        <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center">
          <div className="flex-1">
            <label htmlFor="insights-focus-query" className="sr-only">
              Strategic analysis focus question
            </label>
            <input
              id="insights-focus-query"
              type="text"
              value={focusQuery}
              onChange={(e) => setFocusQuery(e.target.value)}
              placeholder="Optional strategic focus before refreshing analysis (e.g. 'agentic developer workflows & cybersecurity')..."
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
            />
          </div>
          {analysis?.generated_at ? (
            <span className="shrink-0 text-xs text-[#667085] tabular-nums">
              Last synthesized: {formatDateTime(analysis.generated_at)}
            </span>
          ) : null}
        </CardContent>
      </Card>

      {analyzeError ? (
        <div
          role="alert"
          className="rounded-xl border border-[#B42318]/25 bg-[#B42318]/5 px-4 py-3 text-xs text-[#B42318]"
        >
          {analyzeError}
        </div>
      ) : null}

      {/* Stored Filters */}
      <InsightsFiltersBar
        competitors={competitors}
        competitorId={competitorId}
        category={category}
        confidence={confidence}
        startDate={startDate}
        endDate={endDate}
        search={searchInput}
        dateValidationError={dateValidationError}
        hasActiveFilters={hasActiveFilters}
        onCompetitorChange={setCompetitorId}
        onCategoryChange={setCategory}
        onConfidenceChange={setConfidence}
        onStartDateChange={setStartDate}
        onEndDateChange={setEndDate}
        onApplyPresetRange={handleApplyPresetRange}
        onSearchChange={setSearchInput}
        onClearFilters={handleClearFilters}
      />

      {/* Hindsight Memory Attribution & Executive Summary */}
      {analysis?.has_analysis ? (
        <div className="space-y-4">
          <HindsightTelemetryBanner
            hindsight={analysis.hindsight}
            groqModel={analysis.groq_model}
          />

          {analysis.executive_summary ? (
            <Card className="p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-semibold text-[#172033]">
                  Executive Synthesis ({analysis.total_events_analyzed} MySQL Events Analyzed)
                </p>
                <Badge variant="primary">AI Synthesis</Badge>
              </div>
              <p className="mt-1.5 text-sm leading-6 text-[#172033]">
                {analysis.executive_summary}
              </p>
            </Card>
          ) : null}
        </div>
      ) : null}

      {/* Loading / Error / Empty / Results */}
      {isLoading || isAnalyzing ? (
        <div className="space-y-4">
          <CardSkeleton lines={5} />
          <CardSkeleton lines={5} />
        </div>
      ) : error ? (
        <EmptyState
          icon={Lightbulb}
          title="Unable to load AI Insights"
          description={error}
          action={
            <Button variant="primary" size="sm" onClick={fetchStoredInsights}>
              Retry
            </Button>
          }
        />
      ) : !analysis?.has_analysis ? (
        <EmptyState
          icon={Sparkles}
          title="Generate Evidence-Backed AI Insights"
          description={`Connect to Hindsight Cloud (${analysis?.hindsight?.bank_id || "competitoriq-intel"}) Recall & Reflect alongside Groq to synthesize market trends, strategies, risks, and founder actions from ${analysis?.available_events_in_db ?? 0} stored competitor events.`}
          action={
            <Button variant="primary" size="md" onClick={handleRunAnalysis}>
              <Sparkles className="h-4 w-4" strokeWidth={1.75} />
              Generate AI Insights
            </Button>
          }
        />
      ) : insightsList.length === 0 ? (
        <EmptyState
          icon={Lightbulb}
          title={
            hasActiveFilters
              ? "No insights match these filters"
              : "Insufficient evidence for this analysis scope"
          }
          description={
            hasActiveFilters
              ? "Adjust your competitor, category, evidence strength, date range, or search query—or refresh analysis."
              : analysis.warnings?.[0] || "No extracted events were found in the selected scope."
          }
          action={
            hasActiveFilters ? (
              <Button variant="secondary" size="sm" onClick={handleClearFilters}>
                Clear Filters
              </Button>
            ) : (
              <Button variant="primary" size="sm" onClick={handleRunAnalysis}>
                Refresh Analysis
              </Button>
            )
          }
        />
      ) : (
        <div className="space-y-4">
          {insightsList.map((insight) => (
            <InsightCard key={insight.insight_id} insight={insight} />
          ))}
        </div>
      )}
    </div>
  );
}
