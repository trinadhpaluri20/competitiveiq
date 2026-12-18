import { useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, Lightbulb, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import { useWorkspace } from "../../context/WorkspaceContext";
import { api } from "../../services/api";
import {
  formatDateTime,
  getConfidenceMeta,
  getInsightCategoryMeta,
} from "../../utils/formatters";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  EmptyState,
} from "../ui";

export function AiHighlightsCard() {
  const { refreshTick } = useWorkspace();
  const [snapshot, setSnapshot] = useState(null);
  const [isLoading, setIsLoading] = useState(true);

  useEffect(() => {
    let active = true;
    setIsLoading(true);
    api
      .getInsights()
      .then((data) => {
        if (active) {
          setSnapshot(data);
        }
      })
      .catch(() => {
        if (active) {
          setSnapshot(null);
        }
      })
      .finally(() => {
        if (active) {
          setIsLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [refreshTick]);

  const insights = snapshot?.insights || [];
  const hasInsights = Boolean(snapshot?.has_analysis && insights.length > 0);

  return (
    <Card>
      <CardHeader className="flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <Lightbulb className="h-4 w-4 text-[#4F46E5]" strokeWidth={1.75} />
            <CardTitle>AI Intelligence Highlights</CardTitle>
            {hasInsights ? (
              <Badge variant="primary" className="tabular-nums">
                {insights.length} Synthesized
              </Badge>
            ) : null}
          </div>
          <CardDescription>
            Cross-competitor strategic insights grounded in MySQL events and Hindsight Cloud
            {snapshot?.generated_at ? ` · Updated ${formatDateTime(snapshot.generated_at)}` : ""}
          </CardDescription>
        </div>
        <Link to="/insights" className="shrink-0">
          <Button variant="secondary" size="sm">
            Open AI Insights
            <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
          </Button>
        </Link>
      </CardHeader>

      <CardContent>
        {isLoading && !snapshot ? (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <div className="h-28 animate-pulse rounded-xl border border-[#E6EAF0] bg-[#EEF2F6]" />
            <div className="h-28 animate-pulse rounded-xl border border-[#E6EAF0] bg-[#EEF2F6]" />
          </div>
        ) : !hasInsights ? (
          <EmptyState
            icon={Lightbulb}
            title="No AI Insights synthesized yet"
            description="Open the AI Insights workspace to synthesize market trends, competitor strategies, opportunities, and risks from collected events and Hindsight memory."
            action={
              <Link to="/insights">
                <Button variant="primary" size="sm">
                  Go to AI Insights
                  <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
                </Button>
              </Link>
            }
          />
        ) : (
          <div className="space-y-4">
            {snapshot.executive_summary ? (
              <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-3.5 py-2.5 text-xs leading-5 text-[#172033]">
                <span className="font-semibold text-[#4F46E5]">Executive Synthesis: </span>
                {snapshot.executive_summary}
              </div>
            ) : null}

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              {insights.slice(0, 2).map((ins) => {
                const catMeta = getInsightCategoryMeta(ins.category);
                const confMeta = getConfidenceMeta(ins.confidence);
                return (
                  <div
                    key={ins.insight_id}
                    className="rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] p-4 space-y-2.5"
                  >
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge variant={catMeta.variant}>{catMeta.label}</Badge>
                      <Badge variant={confMeta.variant}>{confMeta.label}</Badge>
                      {ins.related_competitors?.map((name) => (
                        <Badge key={name} variant="neutral">
                          {name}
                        </Badge>
                      ))}
                    </div>

                    <h3 className="text-sm font-semibold text-[#172033]">{ins.title}</h3>
                    <p className="text-xs leading-5 text-[#667085]">{ins.short_explanation}</p>

                    {ins.facts?.length > 0 ? (
                      <div className="flex items-start gap-1.5 text-[11px] leading-4 text-[#172033]">
                        <CheckCircle2
                          className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#16A37A]"
                          strokeWidth={1.75}
                        />
                        <span>{ins.facts[0]}</span>
                      </div>
                    ) : null}

                    {ins.ai_interpretation ? (
                      <div className="flex items-start gap-1.5 rounded-lg border border-[#4F46E5]/15 bg-[#4F46E5]/[0.03] px-2.5 py-2 text-[11px] leading-4 text-[#172033]">
                        <Sparkles
                          className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[#4F46E5]"
                          strokeWidth={1.75}
                        />
                        <span>{ins.ai_interpretation}</span>
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
