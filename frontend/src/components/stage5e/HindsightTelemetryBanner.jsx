import { useState } from "react";
import { AlertTriangle, Brain, ChevronDown, ChevronUp, Database, Sparkles } from "lucide-react";
import { Badge, Card } from "../ui";

export function HindsightTelemetryBanner({ hindsight, groqModel, title = "Hindsight Memory & Synthesis Provenance" }) {
  const [showReflectText, setShowReflectText] = useState(false);

  if (!hindsight) {
    return null;
  }

  return (
    <Card className="border-[#E6EAF0] bg-[#FFFFFF] p-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#4F46E5]/20 bg-[#4F46E5]/10 text-[#4F46E5]">
            <Brain className="h-4 w-4" strokeWidth={1.75} />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-semibold text-[#172033]">{title}</span>
              <Badge variant="neutral">
                <Database className="h-3 w-3" strokeWidth={1.75} />
                Bank: {hindsight.bank_id}
              </Badge>
              {groqModel ? (
                <Badge variant="primary">
                  <Sparkles className="h-3 w-3" strokeWidth={1.75} />
                  {groqModel}
                </Badge>
              ) : null}
            </div>
            <p className="mt-0.5 text-[11px] text-[#667085] tabular-nums">
              {hindsight.recall_used ? (
                <>
                  Recall:{" "}
                  <strong className="text-[#172033]">
                    {hindsight.recall_success
                      ? `${hindsight.recalled_memories_count} memories retrieved`
                      : "Unavailable"}
                  </strong>
                </>
              ) : null}
              {hindsight.recall_used && hindsight.reflect_used ? " · " : null}
              {hindsight.reflect_used ? (
                <>
                  Reflect:{" "}
                  <strong className="text-[#172033]">
                    {hindsight.reflect_success
                      ? `Based on ${hindsight.reflect_based_on_count} historical memories`
                      : "Unavailable"}
                  </strong>
                </>
              ) : null}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {hindsight.recall_used ? (
            <Badge variant={hindsight.recall_success ? "success" : "warning"}>
              {hindsight.recall_success ? "Recall Active" : "Recall Degraded"}
            </Badge>
          ) : null}
          {hindsight.reflect_used ? (
            <Badge variant={hindsight.reflect_success ? "success" : "warning"}>
              {hindsight.reflect_success ? "Reflect Active" : "Reflect Degraded"}
            </Badge>
          ) : null}
          {hindsight.reflect_summary ? (
            <button
              type="button"
              onClick={() => setShowReflectText((prev) => !prev)}
              className="inline-flex items-center gap-1 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-2.5 py-1 text-xs font-medium text-[#172033] hover:bg-[#FFFFFF] cursor-pointer"
            >
              {showReflectText ? (
                <>
                  Hide Reflect Narrative
                  <ChevronUp className="h-3.5 w-3.5" strokeWidth={1.75} />
                </>
              ) : (
                <>
                  View Reflect Narrative
                  <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} />
                </>
              )}
            </button>
          ) : null}
        </div>
      </div>

      {(!hindsight.recall_success && hindsight.recall_error) ||
      (!hindsight.reflect_success && hindsight.reflect_error) ? (
        <div className="mt-3 flex items-start gap-2 rounded-lg border border-[#D99525]/25 bg-[#D99525]/10 px-3 py-2 text-xs text-[#172033]">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#D99525]" strokeWidth={1.75} />
          <div className="space-y-0.5">
            {!hindsight.recall_success && hindsight.recall_error ? (
              <p>Hindsight Recall note: {hindsight.recall_error}</p>
            ) : null}
            {!hindsight.reflect_success && hindsight.reflect_error ? (
              <p>Hindsight Reflect note: {hindsight.reflect_error}</p>
            ) : null}
          </div>
        </div>
      ) : null}

      {showReflectText && hindsight.reflect_summary ? (
        <div className="mt-3 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3 text-xs leading-5 text-[#172033] whitespace-pre-line">
          <p className="mb-1 text-[11px] font-semibold text-[#4F46E5] uppercase tracking-wide">
            Raw Hindsight Reflect Synthesis ({hindsight.bank_id})
          </p>
          {hindsight.reflect_summary}
        </div>
      ) : null}
    </Card>
  );
}
