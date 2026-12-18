import { Calendar, Check, GitCompareArrows } from "lucide-react";
import { Button, Card, CardContent } from "../ui";

export function ComparisonSelectorCard({
  competitors = [],
  selectedIds = [],
  startDate = "",
  endDate = "",
  dateValidationError = "",
  selectionError = "",
  isSubmitting = false,
  onToggleCompetitor,
  onStartDateChange,
  onEndDateChange,
  onApplyPresetRange,
  onSubmit,
}) {
  return (
    <Card>
      <CardContent className="space-y-4 p-5">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
          <div className="space-y-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-[#172033]">
                Select Competitors to Compare
              </span>
              <span className="text-[11px] text-[#667085]">
                Choose at least 2 organizations ({selectedIds.length} selected)
              </span>
            </div>

            <div className="flex flex-wrap gap-2">
              {competitors.map((comp) => {
                const selected = selectedIds.includes(comp.id);
                return (
                  <button
                    key={comp.id}
                    type="button"
                    aria-pressed={selected}
                    onClick={() => onToggleCompetitor(comp.id)}
                    className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                      selected
                        ? "border-[#4F46E5] bg-[#4F46E5]/10 text-[#4F46E5]"
                        : "border-[#E6EAF0] bg-[#FFFFFF] text-[#172033] hover:bg-[#F5F7FA]"
                    }`}
                  >
                    <span
                      className={`flex h-4 w-4 items-center justify-center rounded border ${
                        selected
                          ? "border-[#4F46E5] bg-[#4F46E5] text-white"
                          : "border-[#E6EAF0] bg-[#FFFFFF]"
                      }`}
                    >
                      {selected ? <Check className="h-3 w-3" strokeWidth={2.5} /> : null}
                    </span>
                    <span>{comp.name}</span>
                    <span className="text-[11px] opacity-75 tabular-nums">
                      ({comp.event_count ?? 0})
                    </span>
                  </button>
                );
              })}
            </div>

            {selectionError ? (
              <p role="alert" className="text-xs text-[#B42318]">
                {selectionError}
              </p>
            ) : null}
          </div>

          <div className="shrink-0">
            <Button
              type="button"
              variant="primary"
              size="md"
              onClick={onSubmit}
              disabled={isSubmitting || Boolean(dateValidationError)}
            >
              <GitCompareArrows className="h-4 w-4" strokeWidth={1.75} />
              {isSubmitting ? "Comparing via Hindsight..." : "Generate Comparison"}
            </Button>
          </div>
        </div>

        {/* Date Window */}
        <div className="flex flex-wrap items-center gap-2 border-t border-[#E6EAF0] pt-3">
          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#667085]">
            <Calendar className="h-3.5 w-3.5" strokeWidth={1.75} />
            Comparison Date Window:
          </span>

          <div className="flex flex-wrap items-center gap-1.5">
            <label htmlFor="cmp-start-date" className="sr-only">
              Comparison start date
            </label>
            <input
              id="cmp-start-date"
              type="date"
              value={startDate}
              onChange={(e) => onStartDateChange(e.target.value)}
              className="h-8 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
            />
            <span className="text-xs text-[#667085]">to</span>
            <label htmlFor="cmp-end-date" className="sr-only">
              Comparison end date
            </label>
            <input
              id="cmp-end-date"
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

          {dateValidationError ? (
            <p role="alert" className="w-full text-xs text-[#B42318]">
              {dateValidationError}
            </p>
          ) : null}
        </div>
      </CardContent>
    </Card>
  );
}
