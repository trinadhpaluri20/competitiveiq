import { useCallback, useEffect, useState } from "react";
import {
  Brain,
  ChevronLeft,
  ChevronRight,
  History,
  RefreshCw,
} from "lucide-react";
import {
  TimelineEventNode,
  TimelineFiltersBar,
  TimelinePatternsPanel,
} from "../components/timeline";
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
  toDateInputString,
} from "../utils/formatters";

const PAGE_SIZE = 12;

export function HistoricalTimelinePage() {
  const { refreshTick } = useWorkspace();

  const [competitors, setCompetitors] = useState([]);
  const [competitorId, setCompetitorId] = useState("");
  const [category, setCategory] = useState("");
  const [importance, setImportance] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [sortOrder, setSortOrder] = useState("desc");
  const [includeMemoryContext, setIncludeMemoryContext] = useState(false);
  const [offset, setOffset] = useState(0);

  const [timelineData, setTimelineData] = useState({
    items: [],
    total: 0,
    limit: PAGE_SIZE,
    offset: 0,
    has_more: false,
    sort_order: "desc",
    hindsight: null,
  });
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  useEffect(() => {
    let active = true;
    api
      .listCompetitors({ include_inactive: true })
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

  const fetchTimeline = useCallback(async () => {
    if (dateValidationError) {
      return;
    }
    setIsLoading(true);
    setError("");
    try {
      const params = {
        limit: PAGE_SIZE,
        offset,
        sort_order: sortOrder,
        include_memory_context: includeMemoryContext,
      };
      if (competitorId) {
        params.competitor_id = Number(competitorId);
      }
      if (category) {
        params.category = category;
      }
      if (importance) {
        params.importance = importance;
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

      const res = await api.getTimeline(params);
      setTimelineData({
        items: Array.isArray(res?.items) ? res.items : [],
        total: Number(res?.total || 0),
        limit: Number(res?.limit || PAGE_SIZE),
        offset: Number(res?.offset || 0),
        has_more: Boolean(res?.has_more),
        sort_order: res?.sort_order || sortOrder,
        hindsight: res?.hindsight || null,
      });
    } catch (err) {
      setError(
        extractApiErrorMessage(err, "Unable to load historical timeline from backend.")
      );
    } finally {
      setIsLoading(false);
    }
  }, [
    competitorId,
    category,
    importance,
    startDate,
    endDate,
    debouncedSearch,
    sortOrder,
    includeMemoryContext,
    offset,
    dateValidationError,
  ]);

  useEffect(() => {
    fetchTimeline();
  }, [fetchTimeline, refreshTick]);

  function handleApplyPresetRange(presetKey) {
    setOffset(0);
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
    setImportance("");
    setStartDate("");
    setEndDate("");
    setSearchInput("");
    setDebouncedSearch("");
    setSortOrder("desc");
    setOffset(0);
  }

  const hasActiveFilters = Boolean(
    competitorId ||
      category ||
      importance ||
      startDate ||
      endDate ||
      searchInput.trim() ||
      sortOrder !== "desc"
  );

  const items = timelineData.items;
  const total = timelineData.total;
  const showingFrom = total === 0 ? 0 : offset + 1;
  const showingTo = offset + items.length;
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  // Group chronologically ordered items cleanly by calendar day header
  const groupedByDay = [];
  for (const ev of items) {
    const dayLabel = formatDate(ev.effective_date, "Undated");
    const lastGroup = groupedByDay[groupedByDay.length - 1];
    if (!lastGroup || lastGroup.dayLabel !== dayLabel) {
      groupedByDay.push({ dayLabel, events: [ev] });
    } else {
      lastGroup.events.push(ev);
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Historical Timeline"
        description="Chronological progression of competitor milestones with distinct publication vs. collection dates and Hindsight memory connections."
        badge={
          <Badge variant="primary" className="tabular-nums">
            {total} {total === 1 ? "Event" : "Events"}
          </Badge>
        }
        actions={
          <>
            <Button
              variant={includeMemoryContext ? "primary" : "secondary"}
              size="md"
              onClick={() => {
                setIncludeMemoryContext((prev) => !prev);
                setOffset(0);
              }}
            >
              <Brain className="h-4 w-4" strokeWidth={1.75} />
              {includeMemoryContext ? "Memory Context On" : "Load Batch Memory Context"}
            </Button>
            <Button
              variant="secondary"
              size="md"
              onClick={fetchTimeline}
              disabled={isLoading}
            >
              <RefreshCw
                className={`h-4 w-4 ${isLoading ? "animate-spin" : ""}`}
                strokeWidth={1.75}
              />
              Refresh
            </Button>
          </>
        }
      />

      <TimelineFiltersBar
        competitors={competitors}
        competitorId={competitorId}
        category={category}
        importance={importance}
        startDate={startDate}
        endDate={endDate}
        search={searchInput}
        sortOrder={sortOrder}
        dateValidationError={dateValidationError}
        hasActiveFilters={hasActiveFilters}
        onCompetitorChange={(val) => {
          setCompetitorId(val);
          setOffset(0);
        }}
        onCategoryChange={(val) => {
          setCategory(val);
          setOffset(0);
        }}
        onImportanceChange={(val) => {
          setImportance(val);
          setOffset(0);
        }}
        onStartDateChange={(val) => {
          setStartDate(val);
          setOffset(0);
        }}
        onEndDateChange={(val) => {
          setEndDate(val);
          setOffset(0);
        }}
        onApplyPresetRange={handleApplyPresetRange}
        onSearchChange={(val) => {
          setSearchInput(val);
          setOffset(0);
        }}
        onSortOrderChange={(val) => {
          setSortOrder(val);
          setOffset(0);
        }}
        onClearFilters={handleClearFilters}
      />

      <TimelinePatternsPanel
        competitorId={competitorId}
        startDate={startDate}
        endDate={endDate}
        refreshTick={refreshTick}
      />

      {timelineData.hindsight ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] px-4 py-2.5 text-xs text-[#667085]">
          <span className="inline-flex items-center gap-1.5">
            <Brain className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
            Hindsight Recall batch enrichment ({timelineData.hindsight.bank_id}):{" "}
            <strong className="text-[#172033]">
              {timelineData.hindsight.recall_success
                ? `${timelineData.hindsight.recalled_memories_count} historical memories matched`
                : timelineData.hindsight.recall_error || "Unavailable"}
            </strong>
          </span>
          <Badge variant={timelineData.hindsight.recall_success ? "success" : "warning"}>
            {timelineData.hindsight.recall_success ? "Recall Connected" : "Degraded"}
          </Badge>
        </div>
      ) : null}

      {isLoading ? (
        <div className="space-y-4">
          <CardSkeleton lines={5} />
          <CardSkeleton lines={5} />
        </div>
      ) : error ? (
        <Card className="p-6">
          <EmptyState
            icon={History}
            title="Unable to load historical timeline"
            description={error}
            action={
              <Button variant="primary" size="sm" onClick={fetchTimeline}>
                Retry
              </Button>
            }
          />
        </Card>
      ) : items.length === 0 ? (
        <EmptyState
          icon={History}
          title={
            hasActiveFilters
              ? "No historical events match these filters"
              : "No historical intelligence events yet"
          }
          description={
            hasActiveFilters
              ? "Adjust your competitor, date window, category, importance, or search query."
              : "Collected announcements and extracted events will appear chronologically once monitoring runs."
          }
          action={
            hasActiveFilters ? (
              <Button variant="secondary" size="sm" onClick={handleClearFilters}>
                Clear All Filters
              </Button>
            ) : null
          }
        />
      ) : (
        <div className="space-y-6">
          {groupedByDay.map((group) => (
            <section key={group.dayLabel} className="space-y-3">
              <div className="inline-flex items-center gap-2 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 py-1 text-xs font-semibold text-[#172033]">
                <span>{group.dayLabel}</span>
                <span className="text-[#667085] tabular-nums">
                  ({group.events.length})
                </span>
              </div>

              <div className="space-y-4">
                {group.events.map((ev) => (
                  <TimelineEventNode key={ev.id} event={ev} />
                ))}
              </div>
            </section>
          ))}

          {/* Pagination Footer */}
          <div className="flex flex-col items-center justify-between gap-3 rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] px-4 py-3 text-xs text-[#667085] sm:flex-row">
            <span className="tabular-nums">
              Showing <strong className="text-[#172033]">{showingFrom}</strong>&ndash;
              <strong className="text-[#172033]">{showingTo}</strong> of{" "}
              <strong className="text-[#172033]">{total}</strong> chronological events (Page{" "}
              {currentPage} of {totalPages})
            </span>

            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={offset === 0}
                onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_SIZE))}
              >
                <ChevronLeft className="h-3.5 w-3.5" strokeWidth={1.75} />
                Previous
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={!timelineData.has_more}
                onClick={() => setOffset((prev) => prev + PAGE_SIZE)}
              >
                Next
                <ChevronRight className="h-3.5 w-3.5" strokeWidth={1.75} />
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
