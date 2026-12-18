import { CheckCircle2, ExternalLink, Info, Sparkles } from "lucide-react";
import { Badge, Card, CardDescription, CardHeader, CardTitle } from "../ui";
import { formatDate } from "../../utils/formatters";

export function ComparisonMatrixTable({ dimensions = [], competitors = [] }) {
  if (!dimensions.length || !competitors.length) {
    return null;
  }

  return (
    <Card className="min-w-0 overflow-hidden">
      <CardHeader>
        <CardTitle>Structured Multi-Dimension Comparison Matrix</CardTitle>
        <CardDescription>
          Verified source evidence per dimension alongside concise AI comparative observations; dimensions without records explicitly state &ldquo;Insufficient evidence available&rdquo;
        </CardDescription>
      </CardHeader>

      <div className="w-full overflow-x-auto">
        <table className="w-full min-w-[780px] border-collapse text-left align-top">
          <thead>
            <tr className="border-b border-[#E6EAF0] bg-[#F5F7FA] text-[11px] font-semibold tracking-wide text-[#667085] uppercase">
              <th className="w-60 px-5 py-3.5">Dimension &amp; Cross-Assessment</th>
              {competitors.map((comp) => (
                <th key={comp.competitor_id} className="px-4 py-3.5">
                  <div className="text-[#172033]">{comp.name}</div>
                  <div className="mt-0.5 text-[10px] font-normal normal-case text-[#667085] tabular-nums">
                    {comp.total_events} total events
                  </div>
                </th>
              ))}
            </tr>
          </thead>

          <tbody className="divide-y divide-[#E6EAF0] text-xs">
            {dimensions.map((dim) => (
              <tr key={dim.dimension_key} className="hover:bg-[#F5F7FA]/50">
                <td className="px-5 py-4">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-sm font-semibold text-[#172033]">
                      {dim.dimension_label}
                    </span>
                    <Badge
                      variant={dim.has_sufficient_evidence ? "success" : "neutral"}
                      className="text-[10px]"
                    >
                      {dim.has_sufficient_evidence ? "Evidence Available" : "Insufficient"}
                    </Badge>
                  </div>

                  <div className="mt-2 space-y-2">
                    <div className="rounded-md border border-[#E6EAF0] bg-[#F5F7FA] p-2">
                      <p className="flex items-center gap-1 text-[10px] font-semibold text-[#172033]">
                        <CheckCircle2 className="h-3 w-3 text-[#16A37A]" strokeWidth={1.75} />
                        FACT SUMMARY
                      </p>
                      <p className="mt-1 leading-4 text-[#172033]">{dim.factual_summary}</p>
                    </div>

                    <div className="rounded-md border border-[#4F46E5]/20 bg-[#4F46E5]/[0.03] p-2">
                      <p className="flex items-center gap-1 text-[10px] font-semibold text-[#4F46E5]">
                        <Sparkles className="h-3 w-3" strokeWidth={1.75} />
                        AI INTERPRETATION
                      </p>
                      <p className="mt-1 leading-4 text-[#667085]">{dim.ai_interpretation}</p>
                    </div>
                  </div>
                </td>

                {dim.per_competitor.map((cell) => (
                  <td key={cell.competitor_id} className="px-4 py-4">
                    {cell.status === "insufficient_evidence" ? (
                      <div className="inline-flex items-center gap-1.5 rounded-lg border border-dashed border-[#E6EAF0] bg-[#F5F7FA] px-2.5 py-2 text-[11px] text-[#667085]">
                        <Info className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} />
                        <span>
                          {cell.insufficient_message || "Insufficient evidence available"}
                        </span>
                      </div>
                    ) : (
                      <div className="space-y-2">
                        <Badge variant="primary" className="tabular-nums text-[10px]">
                          {cell.event_count} {cell.event_count === 1 ? "event" : "events"}
                        </Badge>
                        <ul className="list-disc space-y-1 pl-4 leading-4 text-[#172033]">
                          {(cell.facts || []).map((fact, idx) => (
                            <li key={idx}>{fact}</li>
                          ))}
                        </ul>
                        {cell.supporting_events && cell.supporting_events.length > 0 ? (
                          <div className="space-y-1 border-t border-[#E6EAF0] pt-1.5">
                            {cell.supporting_events.slice(0, 3).map((ev) => (
                              <a
                                key={ev.event_id}
                                href={ev.source_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="flex items-center justify-between gap-1 text-[11px] text-[#4F46E5] hover:underline"
                              >
                                <span className="truncate" title={ev.title}>
                                  {ev.published_at ? `${formatDate(ev.published_at)}: ` : ""}
                                  {ev.title}
                                </span>
                                <ExternalLink className="h-3 w-3 shrink-0" strokeWidth={1.75} />
                              </a>
                            ))}
                          </div>
                        ) : null}
                      </div>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
