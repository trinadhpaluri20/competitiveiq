import { Brain, Database, ExternalLink, Info, Link2 } from "lucide-react";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui";
import { formatDate, getHostname } from "../../utils/formatters";

export function ChatContextSidebar({ activeResponse }) {
  const hs = activeResponse?.hindsight;

  return (
    <Card className="sticky top-20 border-[#E6EAF0] bg-[#FFFFFF]">
      <CardHeader className="border-b border-[#E6EAF0] pb-3">
        <div className="flex items-center gap-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg border border-[#4F46E5]/20 bg-[#4F46E5]/10 text-[#4F46E5]">
            <Brain className="h-4 w-4" strokeWidth={1.75} />
          </div>
          <div>
            <CardTitle>Hindsight &amp; Citation Context</CardTitle>
            <CardDescription>Operation-specific memory &amp; source provenance</CardDescription>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4 p-4">
        {!activeResponse ? (
          <div className="rounded-lg border border-dashed border-[#E6EAF0] bg-[#F5F7FA] p-4 text-xs leading-5 text-[#667085]">
            Ask a question to inspect the Hindsight Cloud{" "}
            <span className="font-mono text-[#172033]">competitoriq-intel</span> retrieval count,
            Reflect usage, recalled historical memories, and verified MySQL citations for that response.
          </div>
        ) : (
          <>
            {/* Per-operation telemetry */}
            <div className="space-y-2 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="inline-flex items-center gap-1.5 font-semibold text-[#172033]">
                  <Database className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
                  Bank
                </span>
                <span className="font-mono text-[11px] text-[#172033]">
                  {hs?.bank_id || "competitoriq-intel"}
                </span>
              </div>

              <div className="flex items-center justify-between gap-2">
                <span className="text-[#667085]">Operation Recall</span>
                <Badge variant={hs?.recall_success ? "success" : "warning"}>
                  {hs?.recall_success
                    ? `${hs.recalled_memories_count} retrieved`
                    : "Unavailable"}
                </Badge>
              </div>

              <div className="flex items-center justify-between gap-2">
                <span className="text-[#667085]">Operation Reflect</span>
                {hs?.reflect_used ? (
                  <Badge variant={hs.reflect_success ? "success" : "warning"}>
                    {hs.reflect_success
                      ? `Based on ${hs.reflect_based_on_count} refs`
                      : "Unavailable"}
                  </Badge>
                ) : (
                  <Badge variant="neutral">Not needed</Badge>
                )}
              </div>

              <p className="flex items-start gap-1.5 border-t border-[#E6EAF0] pt-2 text-[11px] leading-4 text-[#667085]">
                <Info className="mt-0.5 h-3 w-3 shrink-0" strokeWidth={1.75} />
                <span>
                  Counts reflect memories retrieved specifically for this question, not total bank inventory.
                </span>
              </p>
            </div>

            {/* Active Citations */}
            <div>
              <p className="mb-2 flex items-center gap-1.5 text-[11px] font-semibold tracking-wide text-[#667085] uppercase">
                <Link2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                Verified Sources ({activeResponse.supporting_events?.length || 0})
              </p>
              {activeResponse.supporting_events?.length > 0 ? (
                <div className="space-y-2">
                  {activeResponse.supporting_events.map((ev) => (
                    <a
                      key={ev.event_id}
                      href={ev.source_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="block rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] p-2.5 text-xs transition-colors hover:border-[#4F46E5]/40 hover:bg-[#F5F7FA]"
                    >
                      <div className="flex items-center justify-between gap-1 text-[11px] text-[#667085]">
                        <span className="font-semibold text-[#172033]">
                          {ev.competitor_name} · #{ev.event_id}
                        </span>
                        <span className="tabular-nums">
                          {ev.published_at ? formatDate(ev.published_at) : ""}
                        </span>
                      </div>
                      <p className="mt-1 line-clamp-2 font-medium text-[#172033]">{ev.title}</p>
                      <div className="mt-1 inline-flex items-center gap-1 text-[11px] text-[#4F46E5]">
                        <span>{getHostname(ev.source_url)}</span>
                        <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                      </div>
                    </a>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-[#667085]">No direct MySQL citations attached.</p>
              )}
            </div>

            {/* Memory References */}
            <div>
              <p className="mb-2 text-[11px] font-semibold tracking-wide text-[#667085] uppercase">
                Recalled Memory Snippets ({activeResponse.historical_memories?.length || 0})
              </p>
              {activeResponse.historical_memories?.length > 0 ? (
                <div className="max-h-72 space-y-2 overflow-y-auto pr-1">
                  {activeResponse.historical_memories.slice(0, 6).map((mem, idx) => (
                    <div
                      key={`${mem.memory_id || "m"}-${idx}`}
                      className="rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] p-2.5 text-xs"
                    >
                      <div className="flex items-center justify-between gap-1 text-[10px] text-[#667085]">
                        <span className="font-semibold text-[#172033]">
                          {mem.competitor || "Memory"}
                        </span>
                        <span className="font-mono">{mem.document_id || ""}</span>
                      </div>
                      <p className="mt-1 line-clamp-3 leading-4 text-[#667085]">{mem.text}</p>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-[#667085]">No recalled memory excerpts.</p>
              )}
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
