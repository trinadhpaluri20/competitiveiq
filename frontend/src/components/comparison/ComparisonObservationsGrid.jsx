import {
  CheckCircle2,
  Compass,
  GitMerge,
  History,
  Scale,
  Sparkles,
} from "lucide-react";
import { SupportingEventsList } from "../stage5e";
import {
  Badge,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "../ui";

function ObservationSectionCard({
  icon: Icon,
  title,
  description,
  observations = [],
  emptyText,
}) {
  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <Icon className="h-4 w-4 text-[#4F46E5]" strokeWidth={1.75} />
          <CardTitle>{title}</CardTitle>
        </div>
        {description ? <CardDescription>{description}</CardDescription> : null}
      </CardHeader>
      <CardContent className="space-y-3">
        {observations.length === 0 ? (
          <p className="text-xs text-[#667085]">
            {emptyText || "Insufficient evidence available."}
          </p>
        ) : (
          observations.map((obs, idx) => {
            const isFact = obs.basis_type === "fact";
            return (
              <div
                key={idx}
                className={`rounded-lg border p-3 ${
                  isFact
                    ? "border-[#E6EAF0] bg-[#F5F7FA]"
                    : "border-[#4F46E5]/20 bg-[#4F46E5]/[0.03]"
                }`}
              >
                <div className="mb-1.5 flex items-center gap-2">
                  <Badge variant={isFact ? "success" : "primary"} className="text-[10px]">
                    {isFact ? "Verified Observation" : "AI Interpretation"}
                  </Badge>
                </div>
                <p className="text-xs leading-5 text-[#172033]">{obs.statement}</p>
                {obs.supporting_events && obs.supporting_events.length > 0 ? (
                  <div className="mt-2.5">
                    <SupportingEventsList events={obs.supporting_events} compact />
                  </div>
                ) : null}
              </div>
            );
          })
        )}
      </CardContent>
    </Card>
  );
}

export function ComparisonObservationsGrid({ comparison }) {
  if (!comparison) {
    return null;
  }

  return (
    <div className="space-y-6">
      {/* Overview: Facts vs AI Interpretation */}
      <Card className="p-5">
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-4">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-[#172033]">
              <CheckCircle2 className="h-4 w-4 text-[#16A37A]" strokeWidth={1.75} />
              <span>FACTS — Observed Comparison Summary</span>
            </div>
            {comparison.overview_facts?.length > 0 ? (
              <ul className="mt-2.5 list-disc space-y-1.5 pl-4 text-xs leading-5 text-[#172033]">
                {comparison.overview_facts.map((fact, idx) => (
                  <li key={idx}>{fact}</li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-xs text-[#667085]">Insufficient evidence available.</p>
            )}
          </div>

          <div className="rounded-lg border border-[#4F46E5]/20 bg-[#4F46E5]/[0.03] p-4">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[#172033]">
                <Sparkles className="h-4 w-4 text-[#4F46E5]" strokeWidth={1.75} />
                <span>AI INTERPRETATION — Strategic Overview</span>
              </div>
              <Badge variant="primary" className="text-[10px]">
                AI Analysis
              </Badge>
            </div>
            <p className="mt-2.5 text-xs leading-5 text-[#172033]">
              {comparison.overview_interpretation || "Insufficient evidence available."}
            </p>
          </div>
        </div>
      </Card>

      {/* 4 Synthesis Quadrants */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <ObservationSectionCard
          icon={History}
          title="Historical Developments"
          description="Chronological progression grounded in stored events and Hindsight memories"
          observations={comparison.historical_developments}
        />
        <ObservationSectionCard
          icon={GitMerge}
          title="Key Similarities"
          description="Shared priorities and converging product/research patterns"
          observations={comparison.key_similarities}
        />
        <ObservationSectionCard
          icon={Scale}
          title="Important Differences"
          description="Observable divergence in strategy, launch cadence, and ecosystem focus"
          observations={comparison.important_differences}
        />
        <ObservationSectionCard
          icon={Compass}
          title="Potential Strategic Implications"
          description="Hypothesized implications for founders and competitive positioning (AI interpretation)"
          observations={comparison.strategic_implications}
        />
      </div>
    </div>
  );
}
