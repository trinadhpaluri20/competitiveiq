import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Building2,
  ExternalLink,
  Globe,
  Newspaper,
  PauseCircle,
  Pencil,
  PlayCircle,
  Plus,
  Radio,
  RefreshCw,
  Rss,
  Trash2,
} from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  CompetitorAvatar,
  CompetitorFormModal,
  ConfirmActionModal,
  SourceFormModal,
} from "../components/competitors";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardSkeleton,
  CardTitle,
  EmptyState,
  PageHeader,
} from "../components/ui";
import { useWorkspace } from "../context/WorkspaceContext";
import { api } from "../services/api";
import {
  extractApiErrorMessage,
  formatCategoryLabel,
  formatDate,
  formatDateTime,
  getAnnouncementStatusMeta,
  getHindsightStatusMeta,
  getImportanceMeta,
  getMonitoringStatusMeta,
} from "../utils/formatters";

export function CompetitorDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { refreshTick } = useWorkspace();

  const [competitor, setCompetitor] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  // Edit competitor modal
  const [isEditOpen, setIsEditOpen] = useState(false);
  const [isEditSubmitting, setIsEditSubmitting] = useState(false);
  const [editError, setEditError] = useState("");

  // Delete competitor modal
  const [isDeleteCompOpen, setIsDeleteCompOpen] = useState(false);
  const [isDeletingComp, setIsDeletingComp] = useState(false);
  const [deleteCompError, setDeleteCompError] = useState("");

  // Source modal
  const [isSourceModalOpen, setIsSourceModalOpen] = useState(false);
  const [editingSource, setEditingSource] = useState(null);
  const [isSourceSubmitting, setIsSourceSubmitting] = useState(false);
  const [sourceError, setSourceError] = useState("");
  const [togglingSourceId, setTogglingSourceId] = useState(null);

  // Source deletion modal
  const [deletingSource, setDeletingSource] = useState(null);
  const [isDeletingSource, setIsDeletingSource] = useState(false);
  const [deleteSourceError, setDeleteSourceError] = useState("");

  const fetchCompetitorDetail = useCallback(async () => {
    setIsLoading(true);
    setError("");
    try {
      const data = await api.getCompetitor(id, { recent_events_limit: 12 });
      setCompetitor(data);
    } catch (err) {
      setError(
        extractApiErrorMessage(err, "Unable to load competitor details from backend.")
      );
    } finally {
      setIsLoading(false);
    }
  }, [id]);

  useEffect(() => {
    fetchCompetitorDetail();
  }, [fetchCompetitorDetail, refreshTick]);

  async function handleUpdateCompetitor(payload) {
    setIsEditSubmitting(true);
    setEditError("");
    try {
      const updated = await api.updateCompetitor(id, payload);
      setCompetitor(updated);
      setIsEditOpen(false);
      setNotice(`Saved changes to "${updated.name}".`);
    } catch (err) {
      setEditError(extractApiErrorMessage(err, "Could not update competitor."));
    } finally {
      setIsEditSubmitting(false);
    }
  }

  async function handleConfirmDeleteCompetitor() {
    setIsDeletingComp(true);
    setDeleteCompError("");
    try {
      const res = await api.deleteCompetitor(id, { strict: false });
      setIsDeleteCompOpen(false);
      if (res?.deleted) {
        navigate("/competitors", { replace: true });
        return;
      }
      setNotice(res?.message || "Competitor archived cleanly.");
      await fetchCompetitorDetail();
    } catch (err) {
      setDeleteCompError(
        extractApiErrorMessage(err, "Could not delete or archive competitor.")
      );
    } finally {
      setIsDeletingComp(false);
    }
  }

  function openAddSource() {
    setEditingSource(null);
    setSourceError("");
    setIsSourceModalOpen(true);
  }

  function openEditSource(source) {
    setEditingSource(source);
    setSourceError("");
    setIsSourceModalOpen(true);
  }

  async function handleSourceSubmit(payload) {
    setIsSourceSubmitting(true);
    setSourceError("");
    try {
      if (editingSource) {
        const updatedSrc = await api.updateCompetitorSource(
          id,
          editingSource.id,
          payload
        );
        setNotice(`Updated source "${updatedSrc.source_name}".`);
      } else {
        const addedSrc = await api.addCompetitorSource(id, payload);
        setNotice(`Added source "${addedSrc.source_name}".`);
      }
      setIsSourceModalOpen(false);
      setEditingSource(null);
      await fetchCompetitorDetail();
    } catch (err) {
      setSourceError(extractApiErrorMessage(err, "Could not save monitoring source."));
    } finally {
      setIsSourceSubmitting(false);
    }
  }

  async function handleToggleSourceActive(source) {
    setTogglingSourceId(source.id);
    setError("");
    try {
      const updated = await api.updateCompetitorSource(id, source.id, {
        is_active: !source.is_active,
      });
      setNotice(
        `${updated.is_active ? "Activated" : "Deactivated"} source "${updated.source_name}".`
      );
      await fetchCompetitorDetail();
    } catch (err) {
      setNotice(
        extractApiErrorMessage(err, `Failed to toggle source "${source.source_name}".`)
      );
    } finally {
      setTogglingSourceId(null);
    }
  }

  async function handleConfirmDeleteSource() {
    if (!deletingSource) {
      return;
    }
    setIsDeletingSource(true);
    setDeleteSourceError("");
    try {
      const res = await api.deleteCompetitorSource(id, deletingSource.id);
      setNotice(res?.message || `Removed source "${deletingSource.source_name}".`);
      setDeletingSource(null);
      await fetchCompetitorDetail();
    } catch (err) {
      setDeleteSourceError(extractApiErrorMessage(err, "Failed to delete source."));
    } finally {
      setIsDeletingSource(false);
    }
  }

  if (isLoading) {
    return (
      <div className="space-y-6">
        <CardSkeleton lines={4} />
        <CardSkeleton lines={5} />
      </div>
    );
  }

  if (error || !competitor) {
    return (
      <div className="space-y-4">
        <Link
          to="/competitors"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#667085] hover:text-[#172033]"
        >
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} />
          Back to Competitors
        </Link>
        <EmptyState
          icon={Building2}
          title="Competitor not available"
          description={error || "The requested competitor record was not found."}
          action={
            <div className="flex items-center gap-2">
              <Button variant="secondary" size="sm" onClick={() => navigate("/competitors")}>
                Back to Competitors
              </Button>
              <Button variant="primary" size="sm" onClick={fetchCompetitorDetail}>
                Retry
              </Button>
            </div>
          }
        />
      </div>
    );
  }

  const statusMeta = getMonitoringStatusMeta(competitor.monitoring_status);
  const sources = competitor.sources || [];
  const recentAnnouncements = competitor.recent_announcements || [];
  const recentEvents = competitor.recent_events || [];
  const categoryEntries = Object.entries(competitor.category_counts || {});
  const importanceCounts = competitor.importance_counts || {};
  const historyTotal =
    (competitor.collected_count || 0) + (competitor.event_count || 0);

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <Link
          to="/competitors"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[#667085] hover:text-[#172033]"
        >
          <ArrowLeft className="h-3.5 w-3.5" strokeWidth={1.75} />
          Back to Competitors
        </Link>
        <Link
          to={`/intelligence?competitor_id=${competitor.id}`}
          className="inline-flex items-center gap-1 text-xs font-medium text-[#4F46E5] hover:text-[#4338CA]"
        >
          Open Filtered Intelligence Feed
          <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
        </Link>
      </div>

      <PageHeader
        title={
          <span className="inline-flex items-center gap-3">
            <CompetitorAvatar
              name={competitor.name}
              logoUrl={competitor.logo_url}
              size="lg"
            />
            <span>{competitor.name}</span>
          </span>
        }
        description={
          competitor.description ||
          `${competitor.industry || "Technology"} competitor profile and monitoring configuration.`
        }
        badge={
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={statusMeta.variant}>
              <Radio className="h-3 w-3" strokeWidth={1.75} />
              {statusMeta.label}
            </Badge>
            <Badge variant={competitor.is_active ? "primary" : "neutral"}>
              {competitor.is_active ? "Monitoring Enabled" : "Archived"}
            </Badge>
          </div>
        }
        actions={
          <>
            <Button variant="secondary" size="sm" onClick={fetchCompetitorDetail}>
              <RefreshCw className="h-3.5 w-3.5" strokeWidth={1.75} />
              Refresh
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                setEditError("");
                setIsEditOpen(true);
              }}
            >
              <Pencil className="h-3.5 w-3.5" strokeWidth={1.75} />
              Edit
            </Button>
            <Button
              variant="danger"
              size="sm"
              onClick={() => {
                setDeleteCompError("");
                setIsDeleteCompOpen(true);
              }}
            >
              <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
              {historyTotal > 0 ? "Archive" : "Delete"}
            </Button>
          </>
        }
      />

      {notice ? (
        <div className="flex items-center justify-between gap-3 rounded-xl border border-[#16A37A]/25 bg-[#16A37A]/10 px-4 py-3 text-xs font-medium text-[#172033]">
          <span>{notice}</span>
          <button
            type="button"
            onClick={() => setNotice("")}
            className="text-xs font-semibold text-[#16A37A] hover:underline cursor-pointer"
          >
            Dismiss
          </button>
        </div>
      ) : null}

      {/* Overview Stats */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="p-4">
          <p className="text-xs font-medium text-[#667085]">Industry & Website</p>
          <p className="mt-1 truncate text-sm font-semibold text-[#172033]">
            {competitor.industry || "Not specified"}
          </p>
          {competitor.website_url ? (
            <a
              href={competitor.website_url}
              target="_blank"
              rel="noopener noreferrer"
              className="mt-1 inline-flex items-center gap-1 text-xs text-[#4F46E5] hover:underline"
            >
              <Globe className="h-3 w-3" strokeWidth={1.75} />
              <span className="truncate">{competitor.website_url}</span>
              <ExternalLink className="h-3 w-3 shrink-0" strokeWidth={1.75} />
            </a>
          ) : (
            <p className="mt-1 text-xs text-[#667085]">No website URL</p>
          )}
        </Card>

        <Card className="p-4">
          <p className="text-xs font-medium text-[#667085]">Configured Sources</p>
          <p className="mt-1 text-2xl font-semibold text-[#172033] tabular-nums">
            {competitor.source_count ?? sources.length}
          </p>
          <p className="mt-1 text-xs text-[#667085] tabular-nums">
            {sources.filter((s) => s.is_active).length} active feeds/pages
          </p>
        </Card>

        <Card className="p-4">
          <p className="text-xs font-medium text-[#667085]">Collected Announcements</p>
          <p className="mt-1 text-2xl font-semibold text-[#172033] tabular-nums">
            {competitor.collected_count ?? 0}
          </p>
          <p className="mt-1 text-xs text-[#667085]">
            Deduplicated public updates
          </p>
        </Card>

        <Card className="p-4">
          <p className="text-xs font-medium text-[#667085]">Extracted Intelligence Events</p>
          <p className="mt-1 text-2xl font-semibold text-[#172033] tabular-nums">
            {competitor.event_count ?? 0}
          </p>
          <p className="mt-1 text-xs text-[#667085] tabular-nums">
            Latest: {formatDate(competitor.latest_activity_at, "No events yet")}
          </p>
        </Card>
      </div>

      {/* Configured Sources Management */}
      <Card>
        <CardHeader className="flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle>Configured Public Sources</CardTitle>
            <CardDescription>
              Manage RSS/Atom feeds and public webpage sources monitored for{" "}
              {competitor.name}
            </CardDescription>
          </div>
          <Button variant="primary" size="sm" onClick={openAddSource}>
            <Plus className="h-3.5 w-3.5" strokeWidth={1.75} />
            Add Source
          </Button>
        </CardHeader>
        <CardContent className="p-0">
          {sources.length === 0 ? (
            <div className="p-5">
              <EmptyState
                icon={Rss}
                title="No sources configured"
                description="Add an official RSS feed or public announcement page to collect intelligence updates."
                action={
                  <Button variant="primary" size="sm" onClick={openAddSource}>
                    <Plus className="h-3.5 w-3.5" strokeWidth={1.75} />
                    Add First Source
                  </Button>
                }
              />
            </div>
          ) : (
            <div className="divide-y divide-[#E6EAF0]">
              {sources.map((src) => {
                const srcStatusMeta = getMonitoringStatusMeta(src.last_status);
                const isBusy = togglingSourceId === src.id;
                return (
                  <div
                    key={src.id}
                    className="flex flex-col gap-3 px-5 py-4 lg:flex-row lg:items-center lg:justify-between"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-[#172033]">
                          {src.source_name}
                        </span>
                        <Badge variant="neutral">
                          {src.source_type === "rss" ? "RSS / Atom" : "Webpage"}
                        </Badge>
                        <Badge variant={src.is_active ? "success" : "neutral"}>
                          {src.is_active ? "Enabled" : "Paused"}
                        </Badge>
                        <Badge variant={srcStatusMeta.variant}>
                          Last run: {srcStatusMeta.label}
                        </Badge>
                      </div>

                      <a
                        href={src.url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex max-w-full items-center gap-1 text-xs text-[#4F46E5] hover:underline"
                      >
                        <span className="truncate">{src.url}</span>
                        <ExternalLink className="h-3 w-3 shrink-0" strokeWidth={1.75} />
                      </a>

                      <div className="flex flex-wrap items-center gap-3 text-[11px] text-[#667085] tabular-nums">
                        <span>Max items: {src.max_items}</span>
                        <span>
                          Last collected:{" "}
                          {formatDateTime(src.last_collected_at, "Never")}
                        </span>
                        <span>Last items: {src.last_items_collected ?? 0}</span>
                      </div>

                      {src.last_error ? (
                        <p className="text-xs text-[#D99525]">
                          Last collector note: {src.last_error}
                        </p>
                      ) : null}
                    </div>

                    <div className="flex shrink-0 flex-wrap items-center gap-2">
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={isBusy}
                        onClick={() => handleToggleSourceActive(src)}
                      >
                        {src.is_active ? (
                          <>
                            <PauseCircle className="h-3.5 w-3.5" strokeWidth={1.75} />
                            Deactivate
                          </>
                        ) : (
                          <>
                            <PlayCircle className="h-3.5 w-3.5" strokeWidth={1.75} />
                            Activate
                          </>
                        )}
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() => openEditSource(src)}
                      >
                        <Pencil className="h-3.5 w-3.5" strokeWidth={1.75} />
                        Edit
                      </Button>
                      <Button
                        variant="danger"
                        size="sm"
                        onClick={() => {
                          setDeleteSourceError("");
                          setDeletingSource(src);
                        }}
                      >
                        <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                        Remove
                      </Button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Historical Activity & Category/Importance Summary */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Historical Event Categories</CardTitle>
            <CardDescription>
              Distribution of extracted intelligence events by category
            </CardDescription>
          </CardHeader>
          <CardContent>
            {categoryEntries.length === 0 ? (
              <p className="text-xs text-[#667085]">
                No intelligence events extracted yet for {competitor.name}. Category distribution will populate after AI extraction runs on collected announcements.
              </p>
            ) : (
              <div className="space-y-3">
                {categoryEntries.map(([category, count]) => {
                  const pct =
                    competitor.event_count > 0
                      ? Math.round((count / competitor.event_count) * 100)
                      : 0;
                  return (
                    <div key={category} className="space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium text-[#172033]">
                          {formatCategoryLabel(category)}
                        </span>
                        <span className="text-[#667085] tabular-nums">
                          {count} ({pct}%)
                        </span>
                      </div>
                      <div className="h-2 w-full overflow-hidden rounded-full bg-[#EEF2F6]">
                        <div
                          className="h-full rounded-full bg-[#4F46E5]"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Importance Breakdown</CardTitle>
            <CardDescription>
              Signal priority distribution across historical events
            </CardDescription>
          </CardHeader>
          <CardContent>
            {competitor.event_count === 0 ? (
              <p className="text-xs text-[#667085]">
                No intelligence events scored yet for {competitor.name}.
              </p>
            ) : (
              <div className="grid grid-cols-3 gap-3">
                {[
                  { key: "high", label: "High", badge: "warning" },
                  { key: "medium", label: "Medium", badge: "primary" },
                  { key: "low", label: "Low", badge: "neutral" },
                ].map((tier) => (
                  <div
                    key={tier.key}
                    className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3"
                  >
                    <Badge variant={tier.badge}>{tier.label}</Badge>
                    <p className="mt-2 text-xl font-semibold text-[#172033] tabular-nums">
                      {importanceCounts[tier.key] ?? 0}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Extracted Intelligence Events */}
      <Card>
        <CardHeader className="flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle>Extracted Intelligence Events</CardTitle>
            <CardDescription>
              Structured competitor events classified by Groq AI with Hindsight memory status
            </CardDescription>
          </div>
          <Link
            to={`/intelligence?competitor_id=${competitor.id}`}
            className="inline-flex items-center gap-1 text-xs font-medium text-[#4F46E5] hover:underline"
          >
            View All Events
            <ArrowRight className="h-3.5 w-3.5" strokeWidth={1.75} />
          </Link>
        </CardHeader>
        <CardContent>
          {recentEvents.length === 0 ? (
            <EmptyState
              icon={Newspaper}
              title="No extracted events yet"
              description="Collected announcements below are stored in MySQL and will appear here as structured events once AI extraction runs."
            />
          ) : (
            <div className="divide-y divide-[#E6EAF0]">
              {recentEvents.map((ev) => {
                const impMeta = getImportanceMeta(ev.importance);
                const memMeta = getHindsightStatusMeta(ev.hindsight_status);
                return (
                  <article key={ev.id} className="py-4 first:pt-0 last:pb-0">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="primary">
                          {formatCategoryLabel(ev.category)}
                        </Badge>
                        <Badge variant={impMeta.variant}>{impMeta.label} Importance</Badge>
                        <Badge variant={memMeta.variant}>{memMeta.label}</Badge>
                      </div>
                      <span className="text-xs text-[#667085] tabular-nums">
                        Published {formatDate(ev.published_at || ev.collected_at)}
                      </span>
                    </div>

                    <h4 className="mt-2 text-sm font-semibold text-[#172033]">
                      {ev.title}
                    </h4>
                    <p className="mt-1 text-xs leading-5 text-[#667085]">
                      {ev.summary || ev.description}
                    </p>

                    <div className="mt-2 flex items-center justify-between gap-3">
                      <a
                        href={ev.source_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-xs font-medium text-[#4F46E5] hover:underline"
                      >
                        View Original Source
                        <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                      </a>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Recent Collected Announcements */}
      <Card>
        <CardHeader>
          <CardTitle>Recent Collected Announcements</CardTitle>
          <CardDescription>
            Raw public announcements retrieved from official RSS feeds and webpages
          </CardDescription>
        </CardHeader>
        <CardContent>
          {recentAnnouncements.length === 0 ? (
            <EmptyState
              icon={Newspaper}
              title="No announcements collected yet"
              description="Once monitoring collects items from configured sources, announcements and their source URLs will appear here."
            />
          ) : (
            <div className="divide-y divide-[#E6EAF0]">
              {recentAnnouncements.map((item) => {
                const statusInfo = getAnnouncementStatusMeta(item.processing_status);
                const sourceHref = item.source_url || item.url || "";
                return (
                  <div
                    key={item.id}
                    className="flex flex-col gap-2 py-3.5 first:pt-0 last:pb-0 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="neutral">
                          {item.source_type === "rss" ? "RSS" : "Webpage"}
                        </Badge>
                        <Badge variant={statusInfo.variant}>{statusInfo.label}</Badge>
                      </div>
                      <p className="truncate text-sm font-medium text-[#172033]">
                        {item.title}
                      </p>
                      {item.summary ? (
                        <p className="line-clamp-2 text-xs leading-5 text-[#667085]">
                          {item.summary}
                        </p>
                      ) : null}
                      <p className="text-[11px] text-[#667085] tabular-nums">
                        Published: {formatDate(item.published_at, "Unknown")} · Collected:{" "}
                        {formatDate(item.collected_at)}
                      </p>
                    </div>

                    {sourceHref ? (
                      <a
                        href={sourceHref}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 py-1.5 text-xs font-medium text-[#172033] hover:bg-[#F5F7FA]"
                      >
                        Source
                        <ExternalLink className="h-3 w-3 text-[#667085]" strokeWidth={1.75} />
                      </a>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Modals */}
      <CompetitorFormModal
        isOpen={isEditOpen}
        initialCompetitor={competitor}
        isSubmitting={isEditSubmitting}
        serverError={editError}
        onClose={() => {
          if (!isEditSubmitting) {
            setIsEditOpen(false);
          }
        }}
        onSubmit={handleUpdateCompetitor}
      />

      <ConfirmActionModal
        isOpen={isDeleteCompOpen}
        title={
          historyTotal > 0
            ? `Archive ${competitor.name}?`
            : `Delete ${competitor.name}?`
        }
        description={`Confirm ${historyTotal > 0 ? "safe archival" : "removal"} for ${competitor.name}.`}
        note={
          historyTotal > 0
            ? `This competitor has ${competitor.collected_count || 0} announcements and ${competitor.event_count || 0} intelligence events. Archiving preserves all historical intelligence while pausing future monitoring.`
            : "No historical announcements or events exist yet. The competitor will be removed permanently."
        }
        confirmLabel={historyTotal > 0 ? "Archive Competitor" : "Delete Competitor"}
        isSubmitting={isDeletingComp}
        error={deleteCompError}
        onCancel={() => {
          if (!isDeletingComp) {
            setIsDeleteCompOpen(false);
          }
        }}
        onConfirm={handleConfirmDeleteCompetitor}
      />

      <SourceFormModal
        isOpen={isSourceModalOpen}
        competitorName={competitor.name}
        initialSource={editingSource}
        isSubmitting={isSourceSubmitting}
        serverError={sourceError}
        onClose={() => {
          if (!isSourceSubmitting) {
            setIsSourceModalOpen(false);
            setEditingSource(null);
          }
        }}
        onSubmit={handleSourceSubmit}
      />

      <ConfirmActionModal
        isOpen={Boolean(deletingSource)}
        title={`Remove source "${deletingSource?.source_name || ""}"?`}
        description="Stop monitoring this public URL for future runs."
        note="Removing a source only stops future collection from this URL. Any announcements and intelligence events previously collected from it remain preserved in historical intelligence."
        confirmLabel="Remove Source"
        isSubmitting={isDeletingSource}
        error={deleteSourceError}
        onCancel={() => {
          if (!isDeletingSource) {
            setDeletingSource(null);
          }
        }}
        onConfirm={handleConfirmDeleteSource}
      />
    </div>
  );
}
