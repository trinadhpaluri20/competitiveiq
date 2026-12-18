import { Calendar, Filter, RotateCcw, Search } from "lucide-react";
import { Button, Card, CardContent } from "../ui";
import { EVENT_CATEGORY_OPTIONS, IMPORTANCE_OPTIONS } from "../../utils/formatters";

export function IntelligenceFiltersBar({
  competitors = [],
  competitorId = "",
  category = "",
  importance = "",
  startDate = "",
  endDate = "",
  search = "",
  dateValidationError = "",
  hasActiveFilters = false,
  onCompetitorChange,
  onCategoryChange,
  onImportanceChange,
  onStartDateChange,
  onEndDateChange,
  onApplyPresetRange,
  onSearchChange,
  onClearFilters,
}) {
  return (
    <Card>
      <CardContent className="space-y-4 p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
          {/* Search Input */}
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[#667085]"
              strokeWidth={1.75}
            />
            <input
              id="feed-search-input"
              type="search"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search titles, descriptions, strategic significance, or companies..."
              aria-label="Search intelligence events"
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] pr-3 pl-9 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:bg-[#FFFFFF] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
            />
          </div>

          {/* Competitor Selector */}
          <div className="w-full lg:w-52">
            <label htmlFor="feed-competitor-filter" className="sr-only">
              Filter by competitor
            </label>
            <select
              id="feed-competitor-filter"
              value={competitorId}
              onChange={(e) => onCompetitorChange(e.target.value)}
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs font-medium text-[#172033] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
            >
              <option value="">All Competitors</option>
              {competitors.map((comp) => (
                <option key={comp.id} value={String(comp.id)}>
                  {comp.name}
                  {!comp.is_active ? " (Archived)" : ""}
                </option>
              ))}
            </select>
          </div>

          {/* Category Selector */}
          <div className="w-full lg:w-48">
            <label htmlFor="feed-category-filter" className="sr-only">
              Filter by event category
            </label>
            <select
              id="feed-category-filter"
              value={category}
              onChange={(e) => onCategoryChange(e.target.value)}
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs font-medium text-[#172033] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
            >
              <option value="">All Categories</option>
              {EVENT_CATEGORY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          {/* Importance Selector */}
          <div className="w-full lg:w-40">
            <label htmlFor="feed-importance-filter" className="sr-only">
              Filter by importance
            </label>
            <select
              id="feed-importance-filter"
              value={importance}
              onChange={(e) => onImportanceChange(e.target.value)}
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs font-medium text-[#172033] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
            >
              <option value="">All Importance</option>
              {IMPORTANCE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label} Importance
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Date Range Row + Clear Action */}
        <div className="flex flex-col gap-3 border-t border-[#E6EAF0] pt-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#667085]">
              <Calendar className="h-3.5 w-3.5" strokeWidth={1.75} />
              Published / Collected Range:
            </span>

            <div className="flex items-center gap-1.5">
              <label htmlFor="feed-start-date" className="sr-only">
                Start date
              </label>
              <input
                id="feed-start-date"
                type="date"
                value={startDate}
                onChange={(e) => onStartDateChange(e.target.value)}
                className="h-8 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
              />
              <span className="text-xs text-[#667085]">to</span>
              <label htmlFor="feed-end-date" className="sr-only">
                End date
              </label>
              <input
                id="feed-end-date"
                type="date"
                value={endDate}
                onChange={(e) => onEndDateChange(e.target.value)}
                className="h-8 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
              />
            </div>

            <div className="flex items-center gap-1">
              {[
                { key: "7d", label: "7D" },
                { key: "30d", label: "30D" },
                { key: "90d", label: "90D" },
                { key: "all", label: "All Time" },
              ].map((preset) => (
                <button
                  key={preset.key}
                  type="button"
                  onClick={() => onApplyPresetRange(preset.key)}
                  className="rounded-md border border-[#E6EAF0] bg-[#F5F7FA] px-2 py-1 text-[11px] font-medium text-[#667085] hover:bg-[#FFFFFF] hover:text-[#172033] cursor-pointer"
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2">
            {hasActiveFilters ? (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={onClearFilters}
              >
                <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} />
                Clear Filters
              </Button>
            ) : (
              <span className="inline-flex items-center gap-1 text-xs text-[#667085]">
                <Filter className="h-3.5 w-3.5" strokeWidth={1.75} />
                Showing all collected events
              </span>
            )}
          </div>
        </div>

        {dateValidationError ? (
          <p role="alert" className="text-xs text-[#B42318]">
            {dateValidationError}
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
