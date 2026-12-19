import { Calendar, Check, FilePlus2 } from "lucide-react";
import { Button, Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui";
import { REPORT_TYPE_OPTIONS } from "../../utils/formatters";

export function ReportGeneratorCard({
  competitors = [],
  reportType,
  selectedCompetitorIds = [],
  startDate = "",
  endDate = "",
  customTitle = "",
  dateValidationError = "",
  isGenerating = false,
  onReportTypeChange,
  onToggleCompetitor,
  onSelectAllCompetitors,
  onStartDateChange,
  onEndDateChange,
  onApplyPresetRange,
  onCustomTitleChange,
  onGenerate,
}) {
  return (
    <Card>
      <CardHeader className="border-b border-[#E6EAF0] pb-4">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle>Generate Competitive Intelligence Report</CardTitle>
            <CardDescription>
              Synthesize verified MySQL events and Hindsight Cloud history into a saved executive
              brief and downloadable PDF
            </CardDescription>
          </div>
          <Button
            type="button"
            variant="primary"
            size="md"
            onClick={onGenerate}
            disabled={isGenerating || Boolean(dateValidationError)}
            className="shrink-0"
          >
            <FilePlus2 className="h-4 w-4" strokeWidth={1.75} />
            {isGenerating ? "Generating Report..." : "Generate Report"}
          </Button>
        </div>
      </CardHeader>

      <CardContent className="space-y-4 p-5">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <div>
            <label
              htmlFor="report-type-select"
              className="mb-1.5 block text-xs font-semibold text-[#172033]"
            >
              Report Type
            </label>
            <select
              id="report-type-select"
              name="reportType"
              value={reportType}
              onChange={(e) => onReportTypeChange(e.target.value)}
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs font-medium text-[#172033] focus:border-[#4F46E5] focus:outline-none cursor-pointer"
            >
              {REPORT_TYPE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="report-custom-title"
              className="mb-1.5 block text-xs font-semibold text-[#172033]"
            >
              Custom Title <span className="font-normal text-[#667085]">(optional)</span>
            </label>
            <input
              id="report-custom-title"
              name="reportCustomTitle"
              type="text"
              autoComplete="off"
              value={customTitle}
              onChange={(e) => onCustomTitleChange(e.target.value)}
              placeholder="e.g., Q4 Frontier AI Competitive Brief"
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:outline-none"
            />
          </div>
        </div>

        {/* Competitors Selector */}
        <div>
          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs font-semibold text-[#172033]">
              Target Competitors{" "}
              <span className="font-normal text-[#667085]">
                ({selectedCompetitorIds.length === 0 ? "All active competitors" : `${selectedCompetitorIds.length} selected`})
              </span>
            </span>
            {competitors.length > 0 ? (
              <button
                type="button"
                onClick={onSelectAllCompetitors}
                className="text-[11px] font-medium text-[#4F46E5] hover:underline cursor-pointer"
              >
                {selectedCompetitorIds.length === competitors.length ? "Clear selection" : "Select all"}
              </button>
            ) : null}
          </div>
          <div className="flex flex-wrap gap-2">
            {competitors.map((comp) => {
              const checked = selectedCompetitorIds.includes(comp.id);
              return (
                <button
                  key={comp.id}
                  type="button"
                  aria-pressed={checked}
                  onClick={() => onToggleCompetitor(comp.id)}
                  className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                    checked
                      ? "border-[#4F46E5] bg-[#4F46E5]/10 text-[#4F46E5]"
                      : "border-[#E6EAF0] bg-[#FFFFFF] text-[#172033] hover:bg-[#F5F7FA]"
                  }`}
                >
                  <span
                    className={`flex h-4 w-4 items-center justify-center rounded border ${
                      checked
                        ? "border-[#4F46E5] bg-[#4F46E5] text-white"
                        : "border-[#E6EAF0] bg-[#FFFFFF]"
                    }`}
                  >
                    {checked ? <Check className="h-3 w-3" strokeWidth={2.5} /> : null}
                  </span>
                  <span>{comp.name}</span>
                </button>
              );
            })}
          </div>
        </div>

        {/* Date Window */}
        <div className="flex flex-wrap items-center gap-2 border-t border-[#E6EAF0] pt-3">
          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#667085]">
            <Calendar className="h-3.5 w-3.5" strokeWidth={1.75} />
            Analysis Period:
          </span>

          <div className="flex flex-wrap items-center gap-1.5">
            <label htmlFor="report-start-date" className="sr-only">
              Report start date
            </label>
            <input
              id="report-start-date"
              name="reportStartDate"
              type="date"
              value={startDate}
              onChange={(e) => onStartDateChange(e.target.value)}
              className="h-8 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
            />
            <span className="text-xs text-[#667085]">to</span>
            <label htmlFor="report-end-date" className="sr-only">
              Report end date
            </label>
            <input
              id="report-end-date"
              name="reportEndDate"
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
            ].map((p) => (
              <button
                key={p.key}
                type="button"
                onClick={() => onApplyPresetRange(p.key)}
                className="rounded-md border border-[#E6EAF0] bg-[#F5F7FA] px-2 py-1 text-[11px] font-medium text-[#667085] hover:bg-[#FFFFFF] hover:text-[#172033] cursor-pointer"
              >
                {p.label}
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
