import {
  AlertCircle,
  Brain,
  CheckCircle2,
  ExternalLink,
  Quote,
  Sparkles,
} from "lucide-react";
import { Link } from "react-router-dom";
import { Badge, Card } from "../ui";
import {
  formatCategoryLabel,
  formatDate,
  getHindsightStatusMeta,
  getImportanceMeta,
} from "../../utils/formatters";

function getHostname(url) {
  if (!url) {
    return "External Source";
  }
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return "External Source";
  }
}

export function IntelligenceEventCard({ event }) {
  const importanceMeta = getImportanceMeta(event.importance);
  const hindsightMeta = getHindsightStatusMeta(event.hindsight_status);

  const verifiedFacts = Array.isArray(event.verified_facts)
    ? event.verified_facts.filter(Boolean)
    : [];
  const evidenceQuotes = Array.isArray(event.evidence_quotes)
    ? event.evidence_quotes.filter(Boolean)
    : [];
  const keyFeatures = Array.isArray(event.key_features)
    ? event.key_features.filter(Boolean)
    : [];
  const pricesOrMetrics = Array.isArray(event.prices_or_metrics)
    ? event.prices_or_metrics.filter(Boolean)
    : [];

  const confidenceLabel =
    typeof event.confidence === "number"
      ? `${Math.round(event.confidence * 100)}% confidence`
      : event.confidence
      ? `${formatCategoryLabel(event.confidence)} evidence`
      : null;

  return (
    <Card className="overflow-hidden transition-colors hover:border-[#4F46E5]/30">
      <div className="space-y-4 p-5">
        {/* Metadata Header */}
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to={`/competitors/${event.competitor_id}`}
              className="inline-flex items-center rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-2.5 py-0.5 text-xs font-semibold text-[#172033] hover:border-[#4F46E5]/40 hover:text-[#4F46E5]"
            >
              {event.competitor_name}
            </Link>

            <Badge variant="primary">{formatCategoryLabel(event.category)}</Badge>

            <Badge variant={importanceMeta.variant}>
              {importanceMeta.label} Importance
            </Badge>

            <Badge variant={hindsightMeta.variant} title={event.hindsight_document_id || ""}>
              <Brain className="h-3 w-3" strokeWidth={1.75} />
              {hindsightMeta.label}
            </Badge>
          </div>

          <div className="flex shrink-0 flex-wrap items-center gap-2 text-xs text-[#667085] tabular-nums">
            <span>
              Published:{" "}
              <strong className="font-medium text-[#172033]">
                {formatDate(event.published_at, "Date unknown")}
              </strong>
            </span>
            <span aria-hidden="true">·</span>
            <span>Collected: {formatDate(event.collected_at)}</span>
          </div>
        </div>

        {/* Title & Summary */}
        <div>
          <h3 className="text-base font-semibold leading-6 text-[#172033]">
            {event.title}
          </h3>
          <p className="mt-1.5 text-sm leading-6 text-[#667085]">
            {event.description || event.summary}
          </p>
        </div>

        {/* Strict Separation: Verified Facts vs. AI Interpretation */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {/* Verified Facts Panel */}
          <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[#172033]">
                <CheckCircle2 className="h-3.5 w-3.5 text-[#16A37A]" strokeWidth={1.75} />
                <span>Verified Facts &amp; Source Evidence</span>
              </div>
              {confidenceLabel ? (
                <span className="text-[11px] font-medium text-[#667085]">
                  {confidenceLabel}
                </span>
              ) : null}
            </div>

            {verifiedFacts.length > 0 ||
            keyFeatures.length > 0 ||
            pricesOrMetrics.length > 0 ||
            evidenceQuotes.length > 0 ? (
              <div className="mt-2.5 space-y-2.5 text-xs leading-5 text-[#172033]">
                {verifiedFacts.length > 0 ? (
                  <ul className="list-disc space-y-1 pl-4">
                    {verifiedFacts.slice(0, 4).map((fact, idx) => (
                      <li key={idx}>{fact}</li>
                    ))}
                  </ul>
                ) : null}

                {keyFeatures.length > 0 ? (
                  <div>
                    <p className="text-[11px] font-semibold text-[#667085]">
                      Documented Capabilities / Changes
                    </p>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {keyFeatures.slice(0, 5).map((feat, idx) => (
                        <span
                          key={idx}
                          className="rounded-md border border-[#E6EAF0] bg-[#FFFFFF] px-2 py-0.5 text-[11px] text-[#172033]"
                        >
                          {feat}
                        </span>
                      ))}
                    </div>
                  </div>
                ) : null}

                {pricesOrMetrics.length > 0 ? (
                  <div>
                    <p className="text-[11px] font-semibold text-[#667085]">
                      Pricing &amp; Quantitative Figures
                    </p>
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      {pricesOrMetrics.slice(0, 4).map((metric, idx) => (
                        <span
                          key={idx}
                          className="rounded-md border border-[#16A37A]/25 bg-[#16A37A]/10 px-2 py-0.5 text-[11px] font-medium text-[#172033] tabular-nums"
                        >
                          {metric}
                        </span>
                      ))}
                    </div>
                  </div>
                ) : null}

                {evidenceQuotes.length > 0 ? (
                  <blockquote className="flex items-start gap-1.5 border-l-2 border-[#E6EAF0] pl-2.5 text-[11px] italic text-[#667085]">
                    <Quote className="mt-0.5 h-3 w-3 shrink-0" strokeWidth={1.75} />
                    <span>&ldquo;{evidenceQuotes[0]}&rdquo;</span>
                  </blockquote>
                ) : null}
              </div>
            ) : (
              <p className="mt-2 text-xs text-[#667085]">
                Grounds verified in linked primary source; inspect the original announcement below for full source text.
              </p>
            )}
          </div>

          {/* AI Interpretation Panel */}
          <div className="rounded-lg border border-[#4F46E5]/20 bg-[#4F46E5]/[0.03] p-3.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[#172033]">
                <Sparkles className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
                <span>AI Strategic Interpretation</span>
              </div>
              <Badge variant="primary" className="text-[10px]">
                AI Analysis
              </Badge>
            </div>

            {event.business_significance || event.potential_competitive_impact ? (
              <div className="mt-2.5 space-y-2 text-xs leading-5">
                {event.business_significance ? (
                  <div>
                    <p className="text-[11px] font-semibold text-[#667085]">
                      Business Significance
                    </p>
                    <p className="mt-0.5 text-[#172033]">
                      {event.business_significance}
                    </p>
                  </div>
                ) : null}

                {event.potential_competitive_impact ? (
                  <div>
                    <p className="text-[11px] font-semibold text-[#667085]">
                      Potential Competitive Impact
                    </p>
                    <p className="mt-0.5 text-[#172033]">
                      {event.potential_competitive_impact}
                    </p>
                  </div>
                ) : null}

                {event.evidence_strength_rationale ? (
                  <p className="border-t border-[#4F46E5]/15 pt-2 text-[11px] text-[#667085]">
                    Basis: {event.evidence_strength_rationale}
                  </p>
                ) : null}
              </div>
            ) : (
              <p className="mt-2 text-xs text-[#667085]">
                No supplementary AI strategic commentary stored for this item.
              </p>
            )}
          </div>
        </div>

        {/* Hindsight Error Notice if Applicable */}
        {event.hindsight_status === "failed" && event.hindsight_error ? (
          <div className="flex items-center gap-2 rounded-lg border border-[#B42318]/20 bg-[#B42318]/5 px-3 py-2 text-xs text-[#B42318]">
            <AlertCircle className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} />
            <span>Hindsight retention note: {event.hindsight_error}</span>
          </div>
        ) : null}

        {/* Footer Links */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E6EAF0] pt-3 text-xs">
          <div className="flex flex-wrap items-center gap-3">
            <a
              href={event.source_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 font-medium text-[#4F46E5] hover:text-[#4338CA] hover:underline"
            >
              <span>Original Source ({getHostname(event.source_url)})</span>
              <ExternalLink className="h-3.5 w-3.5" strokeWidth={1.75} />
            </a>

            {event.hindsight_document_id ? (
              <span className="text-[11px] text-[#667085]">
                Memory ID: <code className="text-[#172033]">{event.hindsight_document_id}</code>
              </span>
            ) : null}
          </div>

          <Link
            to={`/competitors/${event.competitor_id}`}
            className="font-medium text-[#667085] hover:text-[#172033]"
          >
            View {event.competitor_name} Profile &rarr;
          </Link>
        </div>
      </div>
    </Card>
  );
}
