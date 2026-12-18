import { BarChart3, TrendingUp } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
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
import { formatCategoryLabel, formatShortIsoDate } from "../../utils/formatters";

const SERIES_COLORS = ["#4F46E5", "#16A37A", "#D99525", "#667085"];

const CHART_CATEGORIES = [
  "product_launch",
  "feature_update",
  "research_development",
  "partnership",
  "business_strategy",
  "pricing_change",
];

function CustomTooltip({ active, payload, label }) {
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

export function ComparisonChartsSection({ competitors = [], timeline = [] }) {
  const categoryChartData = CHART_CATEGORIES.map((cat) => {
    const row = { category: formatCategoryLabel(cat) };
    for (const comp of competitors) {
      row[comp.name] = comp.category_counts?.[cat] ?? 0;
    }
    return row;
  }).filter((row) => competitors.some((c) => (row[c.name] || 0) > 0));

  const timelineChartData = timeline.map((pt) => {
    const row = { label: formatShortIsoDate(pt.date) };
    for (const comp of competitors) {
      row[comp.name] = pt.counts_by_competitor?.[comp.name] ?? 0;
    }
    return row;
  });

  return (
    <div className="grid min-w-0 grid-cols-1 gap-6 xl:grid-cols-2">
      {/* Category Activity Mix */}
      <Card className="min-w-0">
        <CardHeader>
          <CardTitle>Activity Mix by Intelligence Category</CardTitle>
          <CardDescription>
            Actual MySQL extracted event counts across strategic categories
          </CardDescription>
        </CardHeader>
        <CardContent>
          {categoryChartData.length === 0 ? (
            <EmptyState
              icon={BarChart3}
              title="No categorized events in window"
              description="Widen the date range or run monitoring to view category comparisons."
            />
          ) : (
            <div className="h-[260px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={categoryChartData}
                  margin={{ top: 8, right: 12, left: -16, bottom: 4 }}
                >
                  <CartesianGrid stroke="#E6EAF0" strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="category"
                    tick={{ fill: "#667085", fontSize: 11 }}
                    axisLine={{ stroke: "#E6EAF0" }}
                    tickLine={false}
                  />
                  <YAxis
                    allowDecimals={false}
                    tick={{ fill: "#667085", fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip content={<CustomTooltip />} />
                  <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
                  {competitors.map((comp, idx) => (
                    <Bar
                      key={comp.competitor_id}
                      dataKey={comp.name}
                      name={comp.name}
                      fill={SERIES_COLORS[idx % SERIES_COLORS.length]}
                      radius={[4, 4, 0, 0]}
                      maxBarSize={32}
                    />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Historical Activity Trend */}
      <Card className="min-w-0">
        <CardHeader>
          <CardTitle>Historical Activity Progression</CardTitle>
          <CardDescription>
            Daily volume of extracted events across actual publication/collection dates
          </CardDescription>
        </CardHeader>
        <CardContent>
          {timelineChartData.length === 0 ? (
            <EmptyState
              icon={TrendingUp}
              title="No historical dates in window"
              description="No dated events exist for these competitors inside the chosen date window."
            />
          ) : (
            <div className="h-[260px] w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart
                  data={timelineChartData}
                  margin={{ top: 8, right: 12, left: -16, bottom: 4 }}
                >
                  <CartesianGrid stroke="#E6EAF0" strokeDasharray="3 3" vertical={false} />
                  <XAxis
                    dataKey="label"
                    tick={{ fill: "#667085", fontSize: 11 }}
                    axisLine={{ stroke: "#E6EAF0" }}
                    tickLine={false}
                  />
                  <YAxis
                    allowDecimals={false}
                    tick={{ fill: "#667085", fontSize: 11 }}
                    axisLine={false}
                    tickLine={false}
                  />
                  <Tooltip content={<CustomTooltip />} />
                  <Legend wrapperStyle={{ fontSize: "12px", paddingTop: "8px" }} />
                  {competitors.map((comp, idx) => (
                    <Line
                      key={comp.competitor_id}
                      type="monotone"
                      dataKey={comp.name}
                      name={comp.name}
                      stroke={SERIES_COLORS[idx % SERIES_COLORS.length]}
                      strokeWidth={2}
                      dot={{ r: 3 }}
                      activeDot={{ r: 5 }}
                    />
                  ))}
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
