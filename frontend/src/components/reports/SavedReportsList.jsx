import { Download, FileText, Search, Trash2 } from "lucide-react";
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState } from "../ui";
import { formatDateTime, REPORT_TYPE_OPTIONS } from "../../utils/formatters";

export function SavedReportsList({
  reports = [],
  competitors = [],
  activeReportId,
  search = "",
  filterType = "",
  filterCompetitorId = "",
  downloadingPdfId = null,
  onSearchChange,
  onFilterTypeChange,
  onFilterCompetitorChange,
  onSelectReport,
  onDownloadPdf,
  onRequestDelete,
}) {
  return (
    <Card className="min-w-0">
      <CardHeader className="border-b border-[#E6EAF0] pb-3">
        <CardTitle>Saved Reports ({reports.length})</CardTitle>

        <div className="mt-3 space-y-2">
          <div className="relative">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 h-3.5 w-3.5 -translate-y-1/2 text-[#667085]"
              strokeWidth={1.75}
            />
            <input
              id="reports-archive-search"
              name="reportsArchiveSearch"
              type="search"
              aria-label="Search saved reports"
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
              placeholder="Search title, summary, or company..."
              className="h-8 w-full rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] pr-3 pl-8 text-xs text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:bg-[#FFFFFF] focus:outline-none"
            />
          </div>

          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
            <select
              id="reports-filter-type"
              name="reportsFilterType"
              aria-label="Filter reports by type"
              value={filterType}
              onChange={(e) => onFilterTypeChange(e.target.value)}
              className="h-8 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none cursor-pointer"
            >
              <option value="">All Report Types</option>
              {REPORT_TYPE_OPTIONS.map((t) => (
                <option key={t.value} value={t.value}>
                  {t.label}
                </option>
              ))}
            </select>

            <select
              id="reports-filter-competitor"
              name="reportsFilterCompetitor"
              aria-label="Filter reports by competitor"
              value={filterCompetitorId}
              onChange={(e) => onFilterCompetitorChange(e.target.value)}
              className="h-8 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none cursor-pointer"
            >
              <option value="">All Competitors</option>
              {competitors.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
        </div>
      </CardHeader>

      <CardContent className="max-h-[70vh] space-y-2.5 overflow-y-auto p-3.5">
        {reports.length === 0 ? (
          <EmptyState
            icon={FileText}
            title="No saved reports yet"
            description="Select a report type and competitors above to generate and persist your first PDF-ready intelligence report."
          />
        ) : (
          reports.map((rep) => {
            const isSelected = rep.id === activeReportId;
            return (
              <div
                key={rep.id}
                onClick={() => onSelectReport(rep.id)}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onSelectReport(rep.id);
                  }
                }}
                className={`rounded-xl border p-3.5 transition-colors cursor-pointer ${
                  isSelected
                    ? "border-[#4F46E5] bg-[#4F46E5]/[0.04]"
                    : "border-[#E6EAF0] bg-[#FFFFFF] hover:bg-[#F5F7FA]"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-1.5">
                  <Badge variant="primary" className="text-[10px]">
                    {rep.report_type_label}
                  </Badge>
                  <span className="text-[11px] text-[#667085] tabular-nums">
                    {formatDateTime(rep.created_at)}
                  </span>
                </div>

                <h3 className="mt-2 line-clamp-2 text-xs font-semibold text-[#172033]">
                  {rep.title}
                </h3>
                <p className="mt-1 line-clamp-2 text-[11px] leading-4 text-[#667085]">
                  {rep.summary}
                </p>

                <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-[#E6EAF0] pt-2">
                  <div className="flex flex-wrap items-center gap-1.5 text-[10px] text-[#667085] tabular-nums">
                    <span>{rep.competitor_names?.join(", ") || "All Competitors"}</span>
                    <span>· {rep.based_on_count} memory refs</span>
                  </div>

                  <div
                    className="flex items-center gap-1"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={downloadingPdfId === rep.id}
                      onClick={() => onDownloadPdf(rep)}
                      aria-label={`Download PDF for ${rep.title}`}
                      title="Export PDF"
                    >
                      <Download className="h-3.5 w-3.5" strokeWidth={1.75} />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => onRequestDelete(rep)}
                      aria-label={`Delete report ${rep.title}`}
                      title="Delete Report"
                    >
                      <Trash2 className="h-3.5 w-3.5 text-[#B42318]" strokeWidth={1.75} />
                    </Button>
                  </div>
                </div>
              </div>
            );
          })
        )}
      </CardContent>
    </Card>
  );
}
