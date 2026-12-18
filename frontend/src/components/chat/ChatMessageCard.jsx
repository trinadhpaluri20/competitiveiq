import { useState } from "react";
import {
  AlertTriangle,
  Brain,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  History,
  Lightbulb,
  RotateCcw,
  Sparkles,
  User,
} from "lucide-react";
import { SupportingEventsList } from "../stage5e";
import { Badge, Button, Card } from "../ui";
import { formatDate, formatDateTime, getHostname } from "../../utils/formatters";

function buildCopyText(resp) {
  const sections = [`QUESTION:\n${resp.question}`, `ANSWER:\n${resp.answer}`];
  if (resp.source_evidence_facts?.length) {
    sections.push(
      `SOURCE EVIDENCE:\n${resp.source_evidence_facts.map((f) => `- ${f}`).join("\n")}`
    );
  }
  if (resp.historical_context_summary) {
    sections.push(`HISTORICAL CONTEXT:\n${resp.historical_context_summary}`);
  }
  if (resp.ai_interpretation) {
    sections.push(`AI INTERPRETATION:\n${resp.ai_interpretation}`);
  }
  if (resp.suggested_actions?.length) {
    sections.push(
      `SUGGESTED ACTION:\n${resp.suggested_actions.map((a) => `- ${a}`).join("\n")}`
    );
  }
  if (resp.limitations) {
    sections.push(`EVIDENCE LIMITATIONS:\n${resp.limitations}`);
  }
  if (resp.supporting_events?.length) {
    sections.push(
      `SOURCES:\n${resp.supporting_events
        .map((e) => `- [${e.competitor_name}] ${e.title}: ${e.source_url}`)
        .join("\n")}`
    );
  }
  return sections.join("\n\n");
}

export function ChatMessageCard({
  message,
  isSelected,
  onSelect,
  onRetry,
}) {
  const [showSources, setShowSources] = useState(false);
  const [showMemories, setShowMemories] = useState(false);
  const [copied, setCopied] = useState(false);

  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-xl border border-[#4F46E5]/20 bg-[#4F46E5]/[0.06] px-4 py-3 text-sm text-[#172033]">
          <div className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold text-[#4F46E5]">
            <User className="h-3.5 w-3.5" strokeWidth={1.75} />
            <span>You</span>
            <span className="font-normal text-[#667085] tabular-nums">
              · {formatDateTime(message.createdAt)}
            </span>
          </div>
          <p className="leading-6 whitespace-pre-wrap">{message.content}</p>
        </div>
      </div>
    );
  }

  if (message.error) {
    return (
      <div
        role="alert"
        className="rounded-xl border border-[#B42318]/25 bg-[#B42318]/5 p-4 text-xs text-[#B42318]"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-start gap-2">
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" strokeWidth={1.75} />
            <div>
              <p className="font-semibold text-[#172033]">Unable to generate grounded response</p>
              <p className="mt-0.5">{message.error}</p>
            </div>
          </div>
          {onRetry ? (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => onRetry(message.question)}
            >
              <RotateCcw className="h-3.5 w-3.5" strokeWidth={1.75} />
              Retry
            </Button>
          ) : null}
        </div>
      </div>
    );
  }

  const data = message.data;
  if (!data) {
    return null;
  }

  const hs = data.hindsight;
  const srcCount = data.supporting_events?.length || 0;
  const memCount = data.historical_memories?.length || 0;

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(buildCopyText(data));
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <Card
      onClick={onSelect}
      className={`p-5 transition-colors ${
        isSelected ? "border-[#4F46E5]/50" : "border-[#E6EAF0] hover:border-[#667085]/35"
      }`}
    >
      {/* Header Meta */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E6EAF0] pb-3">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="primary">
            <Sparkles className="h-3 w-3" strokeWidth={1.75} />
            CompetitorIQ Analyst
          </Badge>
          {data.groq_model ? (
            <Badge variant="neutral">{data.groq_model}</Badge>
          ) : null}
          {hs ? (
            <Badge variant={hs.recall_success ? "success" : "warning"}>
              <Brain className="h-3 w-3" strokeWidth={1.75} />
              Recall: {hs.recalled_memories_count} retrieved
            </Badge>
          ) : null}
          {hs?.reflect_used ? (
            <Badge variant={hs.reflect_success ? "success" : "warning"}>
              Reflect: {hs.reflect_based_on_count} refs
            </Badge>
          ) : (
            <Badge variant="neutral">Reflect Skipped (Focused Lookup)</Badge>
          )}
        </div>

        <div className="flex items-center gap-2">
          <span className="text-[11px] text-[#667085] tabular-nums">
            {formatDateTime(data.generated_at)}
          </span>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={(e) => {
              e.stopPropagation();
              handleCopy();
            }}
          >
            {copied ? (
              <>
                <Check className="h-3.5 w-3.5 text-[#16A37A]" strokeWidth={2} />
                Copied
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5" strokeWidth={1.75} />
                Copy Answer
              </>
            )}
          </Button>
        </div>
      </div>

      {/* Primary Answer */}
      <div className="mt-4 space-y-4">
        <div>
          <p className="text-[11px] font-semibold tracking-wide text-[#4F46E5] uppercase">
            ANSWER
          </p>
          <p className="mt-1.5 text-sm leading-6 text-[#172033]">{data.answer}</p>
        </div>

        {/* Source Evidence Facts */}
        <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3.5">
          <p className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wide text-[#172033] uppercase">
            <CheckCircle2 className="h-3.5 w-3.5 text-[#16A37A]" strokeWidth={1.75} />
            SOURCE EVIDENCE — Verified Facts ({srcCount} linked DB events)
          </p>
          {data.source_evidence_facts?.length > 0 ? (
            <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-5 text-[#172033]">
              {data.source_evidence_facts.map((fact, idx) => (
                <li key={idx}>{fact}</li>
              ))}
            </ul>
          ) : (
            <p className="mt-1.5 text-xs text-[#667085]">
              Insufficient verified events directly matched this specific query scope.
            </p>
          )}
        </div>

        {/* Historical Context & AI Interpretation Grid */}
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          <div className="rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] p-3.5">
            <p className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wide text-[#172033] uppercase">
              <History className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
              HISTORICAL CONTEXT ({hs?.bank_id || "competitoriq-intel"})
            </p>
            <p className="mt-1.5 text-xs leading-5 text-[#667085]">
              {data.historical_context_summary}
            </p>
          </div>

          <div className="rounded-lg border border-[#4F46E5]/20 bg-[#4F46E5]/[0.03] p-3.5">
            <div className="flex items-center justify-between gap-2">
              <p className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wide text-[#172033] uppercase">
                <Sparkles className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
                AI INTERPRETATION
              </p>
              <Badge variant="primary" className="text-[10px]">
                Inferred Analysis
              </Badge>
            </div>
            <p className="mt-1.5 text-xs leading-5 text-[#172033]">{data.ai_interpretation}</p>
          </div>
        </div>

        {/* Suggested Actions */}
        {data.suggested_actions?.length > 0 ? (
          <div className="rounded-lg border border-[#16A37A]/25 bg-[#16A37A]/[0.04] p-3.5">
            <p className="flex items-center gap-1.5 text-[11px] font-semibold tracking-wide text-[#16A37A] uppercase">
              <Lightbulb className="h-3.5 w-3.5" strokeWidth={1.75} />
              SUGGESTED ACTION
            </p>
            <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs leading-5 text-[#172033]">
              {data.suggested_actions.map((act, idx) => (
                <li key={idx}>{act}</li>
              ))}
            </ul>
          </div>
        ) : null}

        {/* Limitations */}
        {data.limitations ? (
          <div className="flex items-start gap-2 rounded-lg border border-[#D99525]/25 bg-[#D99525]/10 px-3 py-2 text-xs text-[#172033]">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#D99525]" strokeWidth={1.75} />
            <div>
              <span className="font-semibold">Evidence Limitation: </span>
              {data.limitations}
            </div>
          </div>
        ) : null}

        {/* Expandable Source Evidence & Hindsight Memory Drawers */}
        <div className="flex flex-wrap items-center gap-2 border-t border-[#E6EAF0] pt-3">
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setShowSources((prev) => !prev);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#172033] hover:bg-[#F5F7FA] cursor-pointer"
          >
            <span>Source Evidence Links ({srcCount})</span>
            {showSources ? (
              <ChevronUp className="h-3.5 w-3.5" strokeWidth={1.75} />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} />
            )}
          </button>

          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              setShowMemories((prev) => !prev);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#172033] hover:bg-[#F5F7FA] cursor-pointer"
          >
            <span>Hindsight Memories Retrieved ({memCount})</span>
            {showMemories ? (
              <ChevronUp className="h-3.5 w-3.5" strokeWidth={1.75} />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" strokeWidth={1.75} />
            )}
          </button>
        </div>

        {showSources ? (
          <div onClick={(e) => e.stopPropagation()} className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3">
            <SupportingEventsList events={data.supporting_events} compact />
          </div>
        ) : null}

        {showMemories ? (
          <div onClick={(e) => e.stopPropagation()} className="space-y-2 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3">
            {memCount === 0 ? (
              <p className="text-xs text-[#667085]">
                No memory fragments were returned for this query.
              </p>
            ) : (
              data.historical_memories.map((mem, idx) => (
                <div
                  key={`${mem.memory_id || "mem"}-${idx}`}
                  className="rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] p-2.5 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1.5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-semibold text-[#172033]">
                        {mem.competitor || "Historical Memory"}
                      </span>
                      <Badge variant="neutral" className="text-[10px]">
                        {mem.source_kind === "reflect" ? "Reflect Context" : "Recall"}
                      </Badge>
                      {mem.document_id ? (
                        <span className="font-mono text-[10px] text-[#667085]">
                          {mem.document_id}
                        </span>
                      ) : null}
                    </div>
                    <span className="text-[11px] text-[#667085] tabular-nums">
                      {mem.occurred_start ? formatDate(mem.occurred_start) : ""}
                    </span>
                  </div>
                  <p className="mt-1 leading-4 text-[#667085]">{mem.text}</p>
                  {mem.source_url ? (
                    <a
                      href={mem.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mt-1 inline-block text-[11px] font-medium text-[#4F46E5] hover:underline"
                    >
                      Source: {getHostname(mem.source_url)}
                    </a>
                  ) : null}
                </div>
              ))
            )}
          </div>
        ) : null}
      </div>
    </Card>
  );
}
