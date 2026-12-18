import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle, PageHeader } from "../components/ui";

export function PagePlaceholderView({
  title,
  description,
  stageLabel,
  icon: Icon,
  plannedModules = [],
}) {
  return (
    <div>
      <PageHeader
        title={title}
        description={description}
        badge={<Badge variant="primary">{stageLabel}</Badge>}
      />

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2.5">
            {Icon ? (
              <span className="flex h-8 w-8 items-center justify-center rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] text-[#4F46E5]">
                <Icon className="h-4 w-4" strokeWidth={1.75} />
              </span>
            ) : null}
            <div>
              <CardTitle>{title} Foundation Ready</CardTitle>
              <CardDescription>
                Route shell verified against DESIGN_SPEC.md; full module implementation is scheduled for {stageLabel}.
              </CardDescription>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          {plannedModules.length > 0 ? (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {plannedModules.map((mod) => (
                <div
                  key={mod}
                  className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-3.5 py-3 text-xs font-medium text-[#172033]"
                >
                  {mod}
                </div>
              ))}
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
