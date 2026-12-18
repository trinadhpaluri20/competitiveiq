import { BarChart3 } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
  EmptyState,
} from "../ui";
import { formatShortIsoDate } from "../../utils/formatters";

const SERIES_COLORS = ["#4F46E5", "#16A37A", "#D99525", "#667085"];

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload || payload.length === 0) {
    return null;
  }
  return (
    <div className="rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] p-3 shadow-md">
      <p className="mb-1.5 text-xs font-semibold text-[#172033]">{label}</p>
      <div className="space-y-1">
        {payload.map((entry) => (
          <div key={entry.dataKey} className="flex items-center justify-between gap-4 text-xs">
            <span className="inline-flex items-center gap-1.5 text-[#667085]">
              <span
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: entry.color }}
              />
              {entry.name}
            </span>
            <span className="font-semibold text-[#172033] tabular-nums">{entry.value}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function ActivityAnalyticsCard({ timeline = [], competitors = [] }) {
  const competitorNames = Array.from(
    new Set([
      ...competitors.map((c) => c.competitor_name),
      ...timeline.flatMap((pt) => Object.keys(pt.counts_by_competitor || {})),
    ])
  );

  const chartData = timeline.map((pt) => {
    const row = {
      rawDate: pt.date,
      label: formatShortIsoDate(pt.date),
    };
    for (const name of competitorNames) {
      row[name] = pt.counts_by_competitor?.[name] ?? 0;
    }
    return row;
  });

  return (
    <Card className="h-full">
      <CardHeader>
        <CardTitle>Competitor Activity Analytics</CardTitle>
        <CardDescription>
          Extracted intelligence events grouped by competitor across actual publication dates
        </CardDescription>
      </CardHeader>
      <CardContent>
        {chartData.length === 0 || competitorNames.length === 0 ? (
          <EmptyState
            icon={BarChart3}
            title="No intelligence events in this date window"
            description="Run monitoring or widen the selected date range to view real competitor activity over time."
          />
        ) : (
          <div className="h-[280px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 8, right: 12, left: -16, bottom: 4 }}>
                <CartesianGrid stroke="#E6EAF0" strokeDasharray="3 3" vertical={false} />
                <XAxis
                  dataKey="label"
                  tick={{ fill: "#667085", fontSize: 12 }}
                  axisLine={{ stroke: "#E6EAF0" }}
                  tickLine={false}
                />
                <YAxis
                  allowDecimals={false}
                  tick={{ fill: "#667085", fontSize: 12 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip content={<ChartTooltip />} />
                <Legend
                  wrapperStyle={{ fontSize: "12px", color: "#667085", paddingTop: "8px" }}
                />
                {competitorNames.map((name, idx) => (
                  <Bar
                    key={name}
                    dataKey={name}
                    name={name}
                    fill={SERIES_COLORS[idx % SERIES_COLORS.length]}
                    radius={[4, 4, 0, 0]}
                    maxBarSize={36}
                  />
                ))}
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
