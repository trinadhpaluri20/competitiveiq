import { useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  Brain,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Compass,
  Sparkles,
} from "lucide-react";
import { Link } from "react-router-dom";
import { SupportingEventsList } from "../stage5e";
import { Badge, Card } from "../ui";
import {
  formatDate,
  getConfidenceMeta,
  getInsightCategoryMeta,
} from "../../utils/formatters";

export function InsightCard({ insight }) {
  const [showEvidenceDrawer, setShowEvidenceDrawer] = useState(false);

  const catMeta = getInsightCategoryMeta(insight.category);
  const confMeta = getConfidenceMeta(insight.confidence);
  const supportingEvents = insight.supporting_events || [];
  const memories = insight.historical_memories || [];
  const isEvidenceVerified = insight.evidence_verified !== false;
  const unverifiedClaims = insight.unverified_claims || [];

  return (
    <Card className="flex flex-col justify-between p-5 transition-colors hover:border-[#4F46E5]/30">
      <div className="space-y-4">
        {/* Badges Row */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={catMeta.variant}>{catMeta.label}</Badge>
            <Badge variant={confMeta.variant}>{confMeta.label}</Badge>
            {!isEvidenceVerified ? (
              <Badge variant="warning">Unverified Claim</Badge>
            ) : null}
            {insight.related_competitors?.map((name, idx) => {
              const cid = insight.related_competitor_ids?.[idx];
              return cid ? (
                <Link
                  key={`${name}-${cid}`}
                  to={`/competitors/${cid}`}
                  className="inline-flex items-center rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-2 py-0.5 text-[11px] font-medium text-[#172033] hover:border-[#4F46E5]/40 hover:text-[#4F46E5]"
                >
                  {name}
                </Link>
              ) : (
                <Badge key={name} variant="neutral">
                  {name}
                </Badge>
              );
            })}
          </div>

          {insight.earliest_event_date || insight.latest_event_date ? (
            <span className="text-[11px] text-[#667085] tabular-nums">
              Evidence:{" "}
              {insight.earliest_event_date
                ? formatDate(insight.earliest_event_date)
                : "—"}
              {insight.latest_event_date &&
              insight.latest_event_date !== insight.earliest_event_date
                ? ` – ${formatDate(insight.latest_event_date)}`
                : ""}
            </span>
          ) : null}
        </div>

        {/* Title & Summary */}
        <div>
          <h3 className="text-base font-semibold leading-6 text-[#172033]">
            {insight.title}
          </h3>
          <p className="mt-1 text-sm leading-6 text-[#667085]">
            {insight.short_explanation}
          </p>
        </div>

        {/* FACTS vs AI INTERPRETATION */}
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          {/* Verified Facts */}
          <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[#172033]">
                <CheckCircle2 className="h-3.5 w-3.5 text-[#16A37A]" strokeWidth={1.75} />
                <span>FACTS — Source Evidence</span>
              </div>
              <span className="text-[11px] text-[#667085] tabular-nums">
                {supportingEvents.length} linked {supportingEvents.length === 1 ? "event" : "events"}
              </span>
            </div>

            {insight.facts && insight.facts.length > 0 ? (
              <ul className="mt-2.5 list-disc space-y-1.5 pl-4 text-xs leading-5 text-[#172033]">
                {insight.facts.map((fact, idx) => (
                  <li key={idx}>{fact}</li>
                ))}
              </ul>
            ) : !isEvidenceVerified || unverifiedClaims.length > 0 ? (
              <div className="mt-2.5 space-y-2 rounded-md border border-[#D99525]/25 bg-[#D99525]/[0.08] p-2.5 text-xs text-[#172033]">
                <div className="flex items-start gap-1.5">
                  <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#D99525]" strokeWidth={1.75} />
                  <p className="leading-5">
                    {insight.unverified_claim_notice ||
                      "No supporting MySQL events were cited for this insight; statements below are unverified AI claims."}
                  </p>
                </div>
                {unverifiedClaims.length > 0 ? (
                  <ul className="list-disc space-y-1 pl-4 leading-5 text-[#172033]">
                    {unverifiedClaims.map((claim, idx) => (
                      <li key={idx}>{claim}</li>
                    ))}
                  </ul>
                ) : null}
              </div>
            ) : (
              <p className="mt-2 text-xs text-[#667085]">
                No separate verified factual bullets returned; inspect linked supporting events below.
              </p>
            )}

            {memories.length > 0 ? (
              <div className="mt-3 border-t border-[#E6EAF0] pt-2.5">
                <p className="flex items-center gap-1 text-[11px] font-semibold text-[#172033]">
                  <Brain className="h-3 w-3 text-[#4F46E5]" strokeWidth={1.75} />
                  Hindsight Historical Memory References ({memories.length})
                </p>
                <div className="mt-1.5 space-y-1.5">
                  {memories.slice(0, 2).map((mem, idx) => (
                    <div
                      key={mem.memory_id || idx}
                      className="rounded-md border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 py-1.5 text-[11px] text-[#667085]"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-1 text-[10px]">
                        <span className="font-medium text-[#172033]">
                          {mem.competitor || "Hindsight Bank"}{" "}
                          {mem.document_id ? `(${mem.document_id})` : ""}
                        </span>
                        {mem.occurred_start ? (
                          <span className="tabular-nums">{formatDate(mem.occurred_start)}</span>
                        ) : null}
                      </div>
                      <p className="mt-0.5 line-clamp-2 text-[#172033]">{mem.text}</p>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}
          </div>

          {/* AI Interpretation */}
          <div className="rounded-lg border border-[#4F46E5]/20 bg-[#4F46E5]/[0.03] p-3.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[#172033]">
                <Sparkles className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
                <span>AI INTERPRETATION — Pattern Synthesis</span>
              </div>
              <Badge variant="primary" className="text-[10px]">
                Inferred
              </Badge>
            </div>

            <div className="mt-2.5 space-y-2.5 text-xs leading-5">
              <p className="text-[#172033]">{insight.ai_interpretation}</p>

              <div>
                <p className="text-[11px] font-semibold text-[#667085]">
                  Why This Matters
                </p>
                <p className="mt-0.5 text-[#172033]">{insight.why_it_matters}</p>
              </div>

              <div>
                <p className="text-[11px] font-semibold text-[#667085]">
                  Potential Business Implication
                </p>
                <p className="mt-0.5 text-[#172033]">
                  {insight.potential_business_implication}
                </p>
              </div>
            </div>
          </div>
        </div>

        {/* RECOMMENDATION */}
        <div className="rounded-lg border border-[#16A37A]/25 bg-[#16A37A]/[0.06] px-3.5 py-2.5 text-xs">
          <div className="flex items-start gap-2">
            <Compass className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#16A37A]" strokeWidth={1.75} />
            <div>
              <span className="font-semibold text-[#172033]">
                RECOMMENDATION (Suggested Action):{" "}
              </span>
              <span className="text-[#172033]">{insight.suggested_action}</span>
            </div>
          </div>
        </div>

        {/* Expandable Source Evidence */}
        <div className="border-t border-[#E6EAF0] pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => setShowEvidenceDrawer((prev) => !prev)}
              className="inline-flex items-center gap-1.5 text-xs font-medium text-[#4F46E5] hover:text-[#4338CA] cursor-pointer"
            >
              {showEvidenceDrawer ? (
                <>
                  Hide Supporting Events &amp; Source Links ({supportingEvents.length})
                  <ChevronUp className="h-3.5 w-3.5" strokeWidth={1.75} />
                </>
              ) : (
                <>
                  Inspect Supporting Events &amp; Source Links ({supportingEvents.length})
                  <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} />
                </>
              )}
            </button>

            {supportingEvents[0]?.source_url ? (
              <a
                href={supportingEvents[0].source_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-xs font-medium text-[#667085] hover:text-[#4F46E5]"
              >
                Primary Source
                <ArrowUpRight className="h-3.5 w-3.5" strokeWidth={1.75} />
              </a>
            ) : null}
          </div>

          {showEvidenceDrawer ? (
            <div className="mt-3 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3">
              <SupportingEventsList events={supportingEvents} />
            </div>
          ) : null}
        </div>
      </div>
    </Card>
  );
}
