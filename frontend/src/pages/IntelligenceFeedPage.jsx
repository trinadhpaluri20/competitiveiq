import { useCallback, useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Radar, RefreshCw } from "lucide-react";
import { useSearchParams } from "react-router-dom";
import {
  IntelligenceEventCard,
  IntelligenceFiltersBar,
} from "../components/intelligence";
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
import { extractApiErrorMessage } from "../utils/formatters";

const PAGE_SIZE = 10;

function toDateInputString(date) {
  return date.toISOString().slice(0, 10);
}

export function IntelligenceFeedPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const { globalSearch, setGlobalSearch, refreshTick } = useWorkspace();

  const initialCompId = searchParams.get("competitor_id") || "";
  const initialCategory = searchParams.get("category") || "";
  const initialImportance = searchParams.get("importance") || "";
  const initialSearch = searchParams.get("search") || globalSearch || "";

  const [competitors, setCompetitors] = useState([]);
  const [competitorId, setCompetitorId] = useState(initialCompId);
  const [category, setCategory] = useState(initialCategory);
  const [importance, setImportance] = useState(initialImportance);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [searchInput, setSearchInput] = useState(initialSearch);
  const [debouncedSearch, setDebouncedSearch] = useState(initialSearch);
  const [offset, setOffset] = useState(0);

  const [eventsData, setEventsData] = useState({
    items: [],
    total: 0,
    limit: PAGE_SIZE,
    offset: 0,
    has_more: false,
  });
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");

  // Sync URL query param competitor_id changes (e.g. clicking Dashboard -> View details)
  useEffect(() => {
    const urlCompId = searchParams.get("competitor_id") || "";
    if (urlCompId !== competitorId) {
      setCompetitorId(urlCompId);
      setOffset(0);
    }
    const urlSearch = searchParams.get("search");
    if (urlSearch !== null && urlSearch !== searchInput) {
      setSearchInput(urlSearch);
      setDebouncedSearch(urlSearch);
      setOffset(0);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  // Sync global top navbar search if user submits from top navbar
  useEffect(() => {
    if (globalSearch && globalSearch !== searchInput) {
      setSearchInput(globalSearch);
      setDebouncedSearch(globalSearch);
      setOffset(0);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [globalSearch]);

  // Debounce search text cleanly
  useEffect(() => {
    const handle = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
    }, 250);
    return () => window.clearTimeout(handle);
  }, [searchInput]);

  // Load competitor dropdown options once
  useEffect(() => {
    let active = true;
    api
      .listCompetitors({ include_inactive: true })
      .then((list) => {
        if (active && Array.isArray(list)) {
          setCompetitors(list);
        }
      })
      .catch(() => {
        // Dropdown gracefully falls back to All Competitors
      });
    return () => {
      active = false;
    };
  }, [refreshTick]);

  const dateValidationError =
    startDate && endDate && startDate > endDate
      ? "Start date must be on or before end date."
      : "";

  const fetchEvents = useCallback(async () => {
    if (dateValidationError) {
      return;
    }
    setIsLoading(true);
    setError("");
    try {
      const params = {
        limit: PAGE_SIZE,
        offset,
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

      const data = await api.listEvents(params);
      setEventsData({
        items: Array.isArray(data?.items) ? data.items : [],
        total: Number(data?.total || 0),
        limit: Number(data?.limit || PAGE_SIZE),
        offset: Number(data?.offset || 0),
        has_more: Boolean(data?.has_more),
      });
    } catch (err) {
      setError(
        extractApiErrorMessage(err, "Unable to load intelligence events from backend.")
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
    offset,
    dateValidationError,
  ]);

  useEffect(() => {
    fetchEvents();
  }, [fetchEvents, refreshTick]);

  function handleCompetitorChange(value) {
    setCompetitorId(value);
    setOffset(0);
    const nextParams = new URLSearchParams(searchParams);
    if (value) {
      nextParams.set("competitor_id", value);
    } else {
      nextParams.delete("competitor_id");
    }
    setSearchParams(nextParams, { replace: true });
  }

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
    setGlobalSearch("");
    setOffset(0);
    setSearchParams({}, { replace: true });
  }

  const hasActiveFilters = Boolean(
    competitorId || category || importance || startDate || endDate || searchInput.trim()
  );

  const items = eventsData.items;
  const total = eventsData.total;
  const showingFrom = total === 0 ? 0 : offset + 1;
  const showingTo = offset + items.length;
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-6">
      <PageHeader
        title="Intelligence Feed"
        description="Chronological stream of extracted competitor developments separating source-verified facts from AI strategic interpretation."
        badge={
          <Badge variant="primary" className="tabular-nums">
            {total} {total === 1 ? "Event" : "Events"}
          </Badge>
        }
        actions={
          <Button
            variant="secondary"
            size="md"
            onClick={fetchEvents}
            disabled={isLoading}
          >
            <RefreshCw
              className={`h-4 w-4 ${isLoading ? "animate-spin" : ""}`}
              strokeWidth={1.75}
            />
            Refresh
          </Button>
        }
      />

      <IntelligenceFiltersBar
        competitors={competitors}
        competitorId={competitorId}
        category={category}
        importance={importance}
        startDate={startDate}
        endDate={endDate}
        search={searchInput}
        dateValidationError={dateValidationError}
        hasActiveFilters={hasActiveFilters}
        onCompetitorChange={handleCompetitorChange}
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
        onClearFilters={handleClearFilters}
      />

      {/* Feed Content */}
      {isLoading ? (
        <div className="space-y-4">
          <CardSkeleton lines={5} />
          <CardSkeleton lines={5} />
        </div>
      ) : error ? (
        <Card className="p-6">
          <EmptyState
            icon={Radar}
            title="Unable to load intelligence feed"
            description={error}
            action={
              <Button variant="primary" size="sm" onClick={fetchEvents}>
                Retry
              </Button>
            }
          />
        </Card>
      ) : items.length === 0 ? (
        <EmptyState
          icon={Radar}
          title={
            hasActiveFilters
              ? "No intelligence events match these filters"
              : "No extracted intelligence events yet"
          }
          description={
            hasActiveFilters
              ? "Try broadening the date range, clearing search terms, or resetting competitor/category filters."
              : "Run monitoring to collect announcements and extract structured intelligence events from configured sources."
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
        <div className="space-y-4">
          {items.map((event) => (
            <IntelligenceEventCard key={event.id} event={event} />
          ))}

          {/* Pagination Footer */}
          <div className="flex flex-col items-center justify-between gap-3 rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] px-4 py-3 text-xs text-[#667085] sm:flex-row">
            <span className="tabular-nums">
              Showing <strong className="text-[#172033]">{showingFrom}</strong>&ndash;
              <strong className="text-[#172033]">{showingTo}</strong> of{" "}
              <strong className="text-[#172033]">{total}</strong> events (Page{" "}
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
                disabled={!eventsData.has_more}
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
