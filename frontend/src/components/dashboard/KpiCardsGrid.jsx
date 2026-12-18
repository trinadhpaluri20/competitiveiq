import { Activity, AlertTriangle, Building2, Newspaper } from "lucide-react";
import { Card, CardContent } from "../ui";

export function KpiCardsGrid({ dashboard }) {
  const cards = [
    {
      label: "Total Competitors",
      value: dashboard.total_competitors ?? 0,
      helper: `${dashboard.active_competitors ?? 0} active monitored`,
      icon: Building2,
      iconClass: "text-[#4F46E5] bg-[#4F46E5]/10",
    },
    {
      label: "Total Announcements",
      value: dashboard.total_collected_announcements ?? 0,
      helper: "Collected public updates",
      icon: Newspaper,
      iconClass: "text-[#172033] bg-[#F5F7FA]",
    },
    {
      label: "Important Changes",
      value: dashboard.high_importance_events ?? 0,
      helper: "High-importance events",
      icon: AlertTriangle,
      iconClass: "text-[#D99525] bg-[#D99525]/10",
    },
    {
      label: "AI Intelligence Events",
      value: dashboard.total_extracted_events ?? 0,
      helper: `${dashboard.new_events ?? 0} marked new`,
      icon: Activity,
      iconClass: "text-[#16A37A] bg-[#16A37A]/10",
    },
  ];

  return (
    <section aria-label="Key intelligence metrics" className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {cards.map((item) => {
        const Icon = item.icon;
        return (
          <Card key={item.label}>
            <CardContent className="p-5">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="text-xs font-medium text-[#667085]">{item.label}</p>
                  <p className="mt-2 text-[28px] leading-[34px] font-bold tracking-tight text-[#172033] tabular-nums">
                    {Number(item.value).toLocaleString()}
                  </p>
                </div>
                <span
                  className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[#E6EAF0] ${item.iconClass}`}
                >
                  <Icon className="h-[18px] w-[18px]" strokeWidth={1.75} />
                </span>
              </div>
              <p className="mt-3 text-xs text-[#667085]">{item.helper}</p>
            </CardContent>
          </Card>
        );
      })}
    </section>
  );
}
