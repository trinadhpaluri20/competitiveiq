import {
  AlertTriangle,
  CheckCircle2,
  Download,
  FileText,
  History,
  Lightbulb,
  Sparkles,
  Trash2,
} from "lucide-react";
import { HindsightTelemetryBanner, SupportingEventsList } from "../stage5e";
import { Badge, Button, Card, EmptyState } from "../ui";
import { formatDate, formatDateTime } from "../../utils/formatters";

export function ReportPreviewCanvas({
  report,
  isDownloadingPdf = false,
  onDownloadPdf,
  onRequestDelete,
}) {
  if (!report) {
    return (
      <Card className="p-8">
        <EmptyState
          icon={FileText}
          title="Select or generate a report to preview"
          description="Choose a saved report from the archive or configure report parameters above to generate a document with verified citations and PDF export."
        />
      </Card>
    );
  }

  const periodText = `${
    report.analysis_start_date ? formatDate(report.analysis_start_date) : "All History"
  } — ${report.analysis_end_date ? formatDate(report.analysis_end_date) : "Present"}`;

  return (
    <div className="min-w-0 space-y-4">
      <HindsightTelemetryBanner
        hindsight={report.hindsight}
        groqModel={report.groq_model}
        title="Report Memory Provenance"
      />

      {/* Document Canvas */}
      <Card className="overflow-hidden border-[#E6EAF0] bg-[#FFFFFF]">
        {/* Toolbar / Metadata Banner */}
        <div className="border-b border-[#E6EAF0] bg-[#FFFFFF] p-5 md:p-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-[#E6EAF0] pb-3.5">
            <picture className="flex items-center">
              <source srcSet="/assets/competitoriq-logo-horizontal.webp" type="image/webp" />
              <img
                src="/assets/competitoriq-logo-horizontal.png"
                alt="CompetitorIQ"
                width={1024}
                height={183}
                decoding="async"
                className="block h-6 w-auto object-contain object-left"
              />
            </picture>
            <span className="text-[11px] font-medium tracking-wide text-[#667085]">
              Analyze • Monitor • Grow
            </span>
          </div>

          <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
            <div className="min-w-0 space-y-2">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="primary">{report.report_type_label}</Badge>
                <Badge
                  variant={
                    report.status === "completed"
                      ? "success"
                      : report.status === "insufficient_data"
                      ? "warning"
                      : "neutral"
                  }
                >
                  {report.status === "completed"
                    ? "Verified Report"
                    : report.status === "insufficient_data"
                    ? "Insufficient Evidence"
                    : "Partial / Degraded"}
                </Badge>
                <span className="text-xs text-[#667085] tabular-nums">
                  Report #{report.id}
                </span>
              </div>

              <h2 className="text-xl font-semibold tracking-tight text-[#172033]">
                {report.title}
              </h2>
            </div>

            <div className="flex shrink-0 flex-wrap items-center gap-2">
              <Button
                type="button"
                variant="primary"
                size="sm"
                disabled={isDownloadingPdf}
                onClick={() => onDownloadPdf(report)}
              >
                <Download className="h-3.5 w-3.5" strokeWidth={1.75} />
                {isDownloadingPdf ? "Preparing PDF..." : "Export PDF"}
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => onRequestDelete(report)}
              >
                <Trash2 className="h-3.5 w-3.5 text-[#B42318]" strokeWidth={1.75} />
                Delete
              </Button>
            </div>
          </div>

          <dl className="mt-4 grid grid-cols-1 gap-3 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3.5 text-xs sm:grid-cols-3">
            <div>
              <dt className="text-[11px] font-medium text-[#667085]">Generated</dt>
              <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">
                {formatDateTime(report.generated_at)}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-medium text-[#667085]">Selected Competitors</dt>
              <dd className="mt-0.5 font-semibold text-[#172033]">
                {report.selected_competitors?.join(", ") || "All Competitors"}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] font-medium text-[#667085]">Analysis Period</dt>
              <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">{periodText}</dd>
            </div>
          </dl>
        </div>

        {/* Document Body */}
        <div className="space-y-6 p-5 md:p-6">
          {/* Executive Summary */}
          <section>
            <h3 className="text-sm font-semibold text-[#172033]">Executive Summary</h3>
            <p className="mt-2 text-sm leading-6 text-[#172033]">{report.executive_summary}</p>
          </section>

          {/* Key Developments (Facts) */}
          <section className="rounded-xl border border-[#E6EAF0] bg-[#F5F7FA] p-4">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-[#172033] uppercase">
              <CheckCircle2 className="h-4 w-4 text-[#16A37A]" strokeWidth={1.75} />
              Key Developments — Verified Facts
            </h3>
            {report.key_developments_facts?.length > 0 ? (
              <ul className="mt-2.5 list-disc space-y-1.5 pl-4 text-xs leading-5 text-[#172033]">
                {report.key_developments_facts.map((fact, idx) => (
                  <li key={idx}>{fact}</li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-xs text-[#667085]">
                Insufficient evidence available for this report category and window.
              </p>
            )}
          </section>

          {/* Competitor-Wise Observations */}
          {report.competitor_observations?.length > 0 ? (
            <section className="space-y-3">
              <h3 className="text-sm font-semibold text-[#172033]">
                Competitor-Wise Observations
              </h3>
              <div className="grid grid-cols-1 gap-4">
                {report.competitor_observations.map((obs) => (
                  <div
                    key={obs.competitor_id}
                    className="rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h4 className="text-sm font-semibold text-[#172033]">
                        {obs.competitor_name}
                      </h4>
                      <Badge variant={obs.event_count > 0 ? "primary" : "neutral"}>
                        {obs.event_count} verified events
                      </Badge>
                    </div>

                    {obs.verified_developments?.length > 0 ? (
                      <ul className="mt-2.5 list-disc space-y-1 pl-4 text-xs leading-5 text-[#172033]">
                        {obs.verified_developments.map((dev, i) => (
                          <li key={i}>{dev}</li>
                        ))}
                      </ul>
                    ) : (
                      <p className="mt-2 text-xs text-[#667085]">
                        Insufficient evidence available in this period.
                      </p>
                    )}

                    <div className="mt-3 rounded-lg border border-[#4F46E5]/20 bg-[#4F46E5]/[0.03] px-3 py-2 text-xs">
                      <span className="font-semibold text-[#4F46E5]">AI Interpretation: </span>
                      <span className="text-[#172033]">{obs.analytical_note}</span>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          ) : null}

          {/* Historical Analysis */}
          <section className="rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] p-4">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-[#172033] uppercase">
              <History className="h-4 w-4 text-[#4F46E5]" strokeWidth={1.75} />
              Historical Analysis (Hindsight Context)
            </h3>
            <p className="mt-2 text-xs leading-6 text-[#667085]">{report.historical_analysis}</p>
          </section>

          {/* Trends & Opportunities/Risks */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <section className="rounded-xl border border-[#4F46E5]/20 bg-[#4F46E5]/[0.03] p-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-[#172033] uppercase">
                  <Sparkles className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
                  Evidence-Backed Trends
                </h3>
                <Badge variant="primary" className="text-[10px]">
                  AI Interpretation
                </Badge>
              </div>
              {report.evidence_backed_trends?.length > 0 ? (
                <ul className="mt-2.5 list-disc space-y-1.5 pl-4 text-xs leading-5 text-[#172033]">
                  {report.evidence_backed_trends.map((t, idx) => (
                    <li key={idx}>{t}</li>
                  ))}
                </ul>
              ) : (
                <p className="mt-2 text-xs text-[#667085]">Insufficient evidence available.</p>
              )}
            </section>

            <section className="rounded-xl border border-[#4F46E5]/20 bg-[#4F46E5]/[0.03] p-4">
              <div className="flex items-center justify-between gap-2">
                <h3 className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-[#172033] uppercase">
                  <Sparkles className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
                  Opportunities &amp; Risks
                </h3>
                <Badge variant="primary" className="text-[10px]">
                  AI Interpretation
                </Badge>
              </div>
              {report.opportunities_and_risks?.length > 0 ? (
                <ul className="mt-2.5 list-disc space-y-1.5 pl-4 text-xs leading-5 text-[#172033]">
                  {report.opportunities_and_risks.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              ) : (
                <p className="mt-2 text-xs text-[#667085]">Insufficient evidence available.</p>
              )}
            </section>
          </div>

          {/* Suggested Actions */}
          {report.suggested_actions?.length > 0 ? (
            <section className="rounded-xl border border-[#16A37A]/25 bg-[#16A37A]/[0.04] p-4">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-[#16A37A] uppercase">
                <Lightbulb className="h-4 w-4" strokeWidth={1.75} />
                Suggested Actions (Recommendations)
              </h3>
              <ol className="mt-2 list-decimal space-y-1.5 pl-5 text-xs leading-5 text-[#172033]">
                {report.suggested_actions.map((act, idx) => (
                  <li key={idx}>{act}</li>
                ))}
              </ol>
            </section>
          ) : null}

          {/* Evidence Limitations */}
          {report.evidence_limitations ? (
            <section className="flex items-start gap-2 rounded-xl border border-[#D99525]/25 bg-[#D99525]/10 px-4 py-3 text-xs text-[#172033]">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#D99525]" strokeWidth={1.75} />
              <div>
                <span className="font-semibold">Evidence Limitations: </span>
                {report.evidence_limitations}
              </div>
            </section>
          ) : null}

          {/* Master Source References */}
          <section className="space-y-2.5 border-t border-[#E6EAF0] pt-5">
            <h3 className="text-sm font-semibold text-[#172033]">
              Sources &amp; Verified References ({report.supporting_events?.length || 0})
            </h3>
            <SupportingEventsList events={report.supporting_events} />
          </section>
        </div>
      </Card>
    </div>
  );
}
