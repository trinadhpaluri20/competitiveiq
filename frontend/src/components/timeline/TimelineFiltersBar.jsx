import { ArrowDownUp, Calendar, Filter, RotateCcw, Search } from "lucide-react";
import { Button, Card, CardContent } from "../ui";
import { EVENT_CATEGORY_OPTIONS, IMPORTANCE_OPTIONS } from "../../utils/formatters";

export function TimelineFiltersBar({
  competitors = [],
  competitorId = "",
  category = "",
  importance = "",
  startDate = "",
  endDate = "",
  search = "",
  sortOrder = "desc",
  dateValidationError = "",
  hasActiveFilters = false,
  onCompetitorChange,
  onCategoryChange,
  onImportanceChange,
  onStartDateChange,
  onEndDateChange,
  onApplyPresetRange,
  onSearchChange,
  onSortOrderChange,
  onClearFilters,
}) {
  return (
    <Card>
      <CardContent className="space-y-3 p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[#667085]"
              strokeWidth={1.75}
            />
            <input
              id="timeline-search-input"
              type="search"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search historical events, summaries, or competitors..."
              aria-label="Search historical timeline"
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] pr-3 pl-9 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:bg-[#FFFFFF] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
            />
          </div>

          <div className="w-full lg:w-48">
            <label htmlFor="timeline-competitor-filter" className="sr-only">
              Filter timeline by competitor
            </label>
            <select
              id="timeline-competitor-filter"
              value={competitorId}
              onChange={(e) => onCompetitorChange(e.target.value)}
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs font-medium text-[#172033] focus:border-[#4F46E5] focus:outline-none"
            >
              <option value="">All Competitors</option>
              {competitors.map((comp) => (
                <option key={comp.id} value={String(comp.id)}>
                  {comp.name}
                </option>
              ))}
            </select>
          </div>

          <div className="w-full lg:w-48">
            <label htmlFor="timeline-category-filter" className="sr-only">
              Filter timeline by event category
            </label>
            <select
              id="timeline-category-filter"
              value={category}
              onChange={(e) => onCategoryChange(e.target.value)}
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs font-medium text-[#172033] focus:border-[#4F46E5] focus:outline-none"
            >
              <option value="">All Categories</option>
              {EVENT_CATEGORY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div className="w-full lg:w-40">
            <label htmlFor="timeline-importance-filter" className="sr-only">
              Filter timeline by importance
            </label>
            <select
              id="timeline-importance-filter"
              value={importance}
              onChange={(e) => onImportanceChange(e.target.value)}
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs font-medium text-[#172033] focus:border-[#4F46E5] focus:outline-none"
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

        <div className="flex flex-col gap-3 border-t border-[#E6EAF0] pt-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#667085]">
              <Calendar className="h-3.5 w-3.5" strokeWidth={1.75} />
              Chronological Range:
            </span>

            <div className="flex items-center gap-1.5">
              <label htmlFor="timeline-start-date" className="sr-only">
                Start date
              </label>
              <input
                id="timeline-start-date"
                type="date"
                value={startDate}
                onChange={(e) => onStartDateChange(e.target.value)}
                className="h-8 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
              />
              <span className="text-xs text-[#667085]">to</span>
              <label htmlFor="timeline-end-date" className="sr-only">
                End date
              </label>
              <input
                id="timeline-end-date"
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

          <div className="flex flex-wrap items-center gap-2">
            <div className="inline-flex items-center gap-1.5">
              <ArrowDownUp className="h-3.5 w-3.5 text-[#667085]" strokeWidth={1.75} />
              <label htmlFor="timeline-sort-order" className="sr-only">
                Chronological sort order
              </label>
              <select
                id="timeline-sort-order"
                value={sortOrder}
                onChange={(e) => onSortOrderChange(e.target.value)}
                className="h-8 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs font-medium text-[#172033] focus:border-[#4F46E5] focus:outline-none cursor-pointer"
              >
                <option value="desc">Newest First</option>
                <option value="asc">Oldest First</option>
              </select>
            </div>

            {hasActiveFilters ? (
              <Button type="button" variant="secondary" size="sm" onClick={onClearFilters}>
                <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} />
                Clear Filters
              </Button>
            ) : (
              <span className="inline-flex items-center gap-1 text-xs text-[#667085]">
                <Filter className="h-3.5 w-3.5" strokeWidth={1.75} />
                Real stored timestamps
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
