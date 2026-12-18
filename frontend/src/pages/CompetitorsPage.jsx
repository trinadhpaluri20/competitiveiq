import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Building2,
  ExternalLink,
  Eye,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import { Link } from "react-router-dom";
import {
  CompetitorAvatar,
  CompetitorFormModal,
  ConfirmActionModal,
} from "../components/competitors";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardSkeleton,
  EmptyState,
  PageHeader,
} from "../components/ui";
import { useWorkspace } from "../context/WorkspaceContext";
import { api } from "../services/api";
import {
  extractApiErrorMessage,
  formatDate,
  getMonitoringStatusMeta,
} from "../utils/formatters";

function formatWebsiteLabel(url) {
  if (!url) {
    return "—";
  }
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return url;
  }
}

export function CompetitorsPage() {
  const { refreshTick } = useWorkspace();

  const [competitors, setCompetitors] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [searchTerm, setSearchTerm] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");

  // Add/Edit modal state
  const [isFormOpen, setIsFormOpen] = useState(false);
  const [editingCompetitor, setEditingCompetitor] = useState(null);
  const [isFormSubmitting, setIsFormSubmitting] = useState(false);
  const [formServerError, setFormServerError] = useState("");

  // Delete confirmation modal state
  const [deletingCompetitor, setDeletingCompetitor] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");

  const fetchCompetitors = useCallback(async () => {
    setIsLoading(true);
    setError("");
    try {
      const data = await api.listCompetitors({ include_inactive: true });
      setCompetitors(Array.isArray(data) ? data : []);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Unable to load competitors from backend."));
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchCompetitors();
  }, [fetchCompetitors, refreshTick]);

  const filteredCompetitors = useMemo(() => {
    const query = searchTerm.trim().toLowerCase();
    return competitors.filter((comp) => {
      if (statusFilter === "active" && !comp.is_active) {
        return false;
      }
      if (statusFilter === "archived" && comp.is_active) {
        return false;
      }
      if (!query) {
        return true;
      }
      const haystack = [
        comp.name,
        comp.industry,
        comp.website_url,
        comp.description,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(query);
    });
  }, [competitors, searchTerm, statusFilter]);

  const summaryStats = useMemo(() => {
    const activeCount = competitors.filter((c) => c.is_active).length;
    const sourcesTotal = competitors.reduce((sum, c) => sum + (c.source_count || 0), 0);
    const announcementsTotal = competitors.reduce(
      (sum, c) => sum + (c.collected_count || 0),
      0
    );
    const eventsTotal = competitors.reduce((sum, c) => sum + (c.event_count || 0), 0);
    return {
      total: competitors.length,
      active: activeCount,
      sourcesTotal,
      announcementsTotal,
      eventsTotal,
    };
  }, [competitors]);

  function openAddModal() {
    setEditingCompetitor(null);
    setFormServerError("");
    setIsFormOpen(true);
  }

  function openEditModal(comp) {
    setEditingCompetitor(comp);
    setFormServerError("");
    setIsFormOpen(true);
  }

  async function handleFormSubmit(payload) {
    setIsFormSubmitting(true);
    setFormServerError("");
    try {
      if (editingCompetitor) {
        const updated = await api.updateCompetitor(editingCompetitor.id, payload);
        setNotice(`Updated competitor "${updated.name}".`);
      } else {
        const created = await api.createCompetitor(payload);
        setNotice(`Added competitor "${created.name}".`);
      }
      setIsFormOpen(false);
      setEditingCompetitor(null);
      await fetchCompetitors();
    } catch (err) {
      setFormServerError(
        extractApiErrorMessage(err, "Could not save competitor details.")
      );
    } finally {
      setIsFormSubmitting(false);
    }
  }

  function openDeleteModal(comp) {
    setDeleteError("");
    setDeletingCompetitor(comp);
  }

  async function handleConfirmDelete() {
    if (!deletingCompetitor) {
      return;
    }
    setIsDeleting(true);
    setDeleteError("");
    try {
      const res = await api.deleteCompetitor(deletingCompetitor.id, { strict: false });
      setNotice(
        res?.message ||
          `Completed ${res?.action || "update"} for "${deletingCompetitor.name}".`
      );
      setDeletingCompetitor(null);
      await fetchCompetitors();
    } catch (err) {
      setDeleteError(
        extractApiErrorMessage(err, "Failed to remove or archive competitor.")
      );
    } finally {
      setIsDeleting(false);
    }
  }

  function renderDeleteNote(comp) {
    if (!comp) {
      return "";
    }
    const historyCount = (comp.collected_count || 0) + (comp.event_count || 0);
    if (historyCount > 0) {
      return `This competitor has ${comp.collected_count || 0} collected announcements and ${comp.event_count || 0} intelligence events. To preserve historical intelligence, CompetitorIQ will archive the company and deactivate future source collection instead of deleting its records.`;
    }
    return "This competitor has no collected announcements or extracted events yet and will be permanently deleted along with its uncollected sources.";
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Competitors"
        description="Track competitor organizations, inspect monitoring health, and manage public intelligence sources."
        badge={
          <Badge variant="primary" className="tabular-nums">
            {summaryStats.active} Active
          </Badge>
        }
        actions={
          <>
            <Button
              variant="secondary"
              size="md"
              onClick={fetchCompetitors}
              disabled={isLoading}
            >
              <RefreshCw
                className={`h-4 w-4 ${isLoading ? "animate-spin" : ""}`}
                strokeWidth={1.75}
              />
              Refresh
            </Button>
            <Button variant="primary" size="md" onClick={openAddModal}>
              <Plus className="h-4 w-4" strokeWidth={1.75} />
              Add Competitor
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

      {/* Restrained Summary Metrics Strip */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Card className="p-4">
          <p className="text-xs font-medium text-[#667085]">Tracked Companies</p>
          <p className="mt-1 text-xl font-semibold text-[#172033] tabular-nums">
            {summaryStats.total}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-xs font-medium text-[#667085]">Configured Sources</p>
          <p className="mt-1 text-xl font-semibold text-[#172033] tabular-nums">
            {summaryStats.sourcesTotal}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-xs font-medium text-[#667085]">Collected Announcements</p>
          <p className="mt-1 text-xl font-semibold text-[#172033] tabular-nums">
            {summaryStats.announcementsTotal}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-xs font-medium text-[#667085]">Intelligence Events</p>
          <p className="mt-1 text-xl font-semibold text-[#172033] tabular-nums">
            {summaryStats.eventsTotal}
          </p>
        </Card>
      </div>

      {/* Filter & Search Bar */}
      <Card>
        <CardContent className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="relative w-full sm:max-w-sm">
            <Search
              className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-[#667085]"
              strokeWidth={1.75}
            />
            <input
              id="competitors-search"
              type="search"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder="Search by name, industry, or website..."
              aria-label="Search competitors"
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] pr-3 pl-9 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:bg-[#FFFFFF] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
            />
          </div>

          <div className="flex items-center gap-1.5 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-1">
            {[
              { key: "all", label: "All" },
              { key: "active", label: "Active" },
              { key: "archived", label: "Archived" },
            ].map((tab) => (
              <button
                key={tab.key}
                type="button"
                onClick={() => setStatusFilter(tab.key)}
                className={`rounded-md px-3 py-1 text-xs font-medium transition-colors cursor-pointer ${
                  statusFilter === tab.key
                    ? "bg-[#FFFFFF] text-[#172033] shadow-xs"
                    : "text-[#667085] hover:text-[#172033]"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* Main Content States */}
      {isLoading ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <CardSkeleton lines={4} />
          <CardSkeleton lines={4} />
        </div>
      ) : error ? (
        <Card className="p-6">
          <EmptyState
            icon={Building2}
            title="Unable to load competitors"
            description={error}
            action={
              <Button variant="primary" size="sm" onClick={fetchCompetitors}>
                Retry
              </Button>
            }
          />
        </Card>
      ) : filteredCompetitors.length === 0 ? (
        <EmptyState
          icon={Building2}
          title={
            competitors.length === 0
              ? "No competitors tracked yet"
              : "No matching competitors"
          }
          description={
            competitors.length === 0
              ? "Add your first AI or technology competitor to configure public RSS and webpage monitoring."
              : "Adjust your search query or active status filter to view tracked organizations."
          }
          action={
            competitors.length === 0 ? (
              <Button variant="primary" size="sm" onClick={openAddModal}>
                <Plus className="h-3.5 w-3.5" strokeWidth={1.75} />
                Add Competitor
              </Button>
            ) : (
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setSearchTerm("");
                  setStatusFilter("all");
                }}
              >
                Clear Filters
              </Button>
            )
          }
        />
      ) : (
        <>
          {/* Desktop Enterprise Table */}
          <Card className="hidden overflow-hidden md:block">
            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left">
                <thead>
                  <tr className="border-b border-[#E6EAF0] bg-[#F5F7FA] text-[11px] font-semibold tracking-wide text-[#667085] uppercase">
                    <th className="px-5 py-3">Company</th>
                    <th className="px-4 py-3">Industry</th>
                    <th className="px-4 py-3">Monitoring Status</th>
                    <th className="px-4 py-3 text-right">Sources</th>
                    <th className="px-4 py-3 text-right">Announcements</th>
                    <th className="px-4 py-3 text-right">Events</th>
                    <th className="px-4 py-3">Latest Activity</th>
                    <th className="px-5 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E6EAF0] text-sm">
                  {filteredCompetitors.map((comp) => {
                    const statusMeta = getMonitoringStatusMeta(comp.monitoring_status);
                    return (
                      <tr
                        key={comp.id}
                        className="transition-colors hover:bg-[#F5F7FA]/70"
                      >
                        <td className="px-5 py-4">
                          <div className="flex items-center gap-3">
                            <CompetitorAvatar
                              name={comp.name}
                              logoUrl={comp.logo_url}
                              size="md"
                            />
                            <div className="min-w-0">
                              <Link
                                to={`/competitors/${comp.id}`}
                                className="block truncate font-semibold text-[#172033] hover:text-[#4F46E5]"
                              >
                                {comp.name}
                              </Link>
                              {comp.website_url ? (
                                <a
                                  href={comp.website_url}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="mt-0.5 inline-flex items-center gap-1 text-xs text-[#667085] hover:text-[#4F46E5]"
                                >
                                  <span>{formatWebsiteLabel(comp.website_url)}</span>
                                  <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                                </a>
                              ) : (
                                <span className="text-xs text-[#667085]">
                                  No website listed
                                </span>
                              )}
                            </div>
                          </div>
                        </td>

                        <td className="px-4 py-4 text-xs text-[#667085]">
                          {comp.industry || "—"}
                        </td>

                        <td className="px-4 py-4">
                          <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
                        </td>

                        <td className="px-4 py-4 text-right font-medium text-[#172033] tabular-nums">
                          {comp.source_count ?? 0}
                        </td>

                        <td className="px-4 py-4 text-right font-medium text-[#172033] tabular-nums">
                          {comp.collected_count ?? 0}
                        </td>

                        <td className="px-4 py-4 text-right font-medium text-[#172033] tabular-nums">
                          {comp.event_count ?? 0}
                        </td>

                        <td className="px-4 py-4 text-xs text-[#667085] tabular-nums">
                          {formatDate(comp.latest_activity_at, "No activity")}
                        </td>

                        <td className="px-5 py-4 text-right">
                          <div className="inline-flex items-center justify-end gap-1.5">
                            <Link
                              to={`/competitors/${comp.id}`}
                              aria-label={`View details for ${comp.name}`}
                              className="inline-flex h-8 items-center gap-1 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs font-medium text-[#172033] hover:bg-[#F5F7FA]"
                            >
                              <Eye className="h-3.5 w-3.5 text-[#667085]" strokeWidth={1.75} />
                              Details
                            </Link>
                            <button
                              type="button"
                              onClick={() => openEditModal(comp)}
                              aria-label={`Edit ${comp.name}`}
                              title="Edit competitor"
                              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] text-[#667085] hover:bg-[#F5F7FA] hover:text-[#172033] cursor-pointer"
                            >
                              <Pencil className="h-3.5 w-3.5" strokeWidth={1.75} />
                            </button>
                            <button
                              type="button"
                              onClick={() => openDeleteModal(comp)}
                              aria-label={`Delete or archive ${comp.name}`}
                              title={
                                (comp.collected_count || 0) + (comp.event_count || 0) > 0
                                  ? "Archive competitor"
                                  : "Delete competitor"
                              }
                              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] text-[#667085] hover:border-[#B42318]/30 hover:bg-[#B42318]/5 hover:text-[#B42318] cursor-pointer"
                            >
                              <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Card>

          {/* Mobile Stacked Cards */}
          <div className="grid grid-cols-1 gap-4 md:hidden">
            {filteredCompetitors.map((comp) => {
              const statusMeta = getMonitoringStatusMeta(comp.monitoring_status);
              return (
                <Card key={comp.id} className="p-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className="flex items-center gap-3 min-w-0">
                      <CompetitorAvatar
                        name={comp.name}
                        logoUrl={comp.logo_url}
                        size="md"
                      />
                      <div className="min-w-0">
                        <Link
                          to={`/competitors/${comp.id}`}
                          className="block truncate text-sm font-semibold text-[#172033] hover:text-[#4F46E5]"
                        >
                          {comp.name}
                        </Link>
                        <p className="truncate text-xs text-[#667085]">
                          {comp.industry || "No industry set"}
                        </p>
                      </div>
                    </div>
                    <Badge variant={statusMeta.variant}>{statusMeta.label}</Badge>
                  </div>

                  {comp.website_url ? (
                    <a
                      href={comp.website_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="mt-3 inline-flex items-center gap-1 text-xs font-medium text-[#4F46E5] hover:underline"
                    >
                      {formatWebsiteLabel(comp.website_url)}
                      <ExternalLink className="h-3 w-3" strokeWidth={1.75} />
                    </a>
                  ) : null}

                  <dl className="mt-3 grid grid-cols-2 gap-3 border-t border-[#E6EAF0] pt-3 text-xs">
                    <div>
                      <dt className="text-[#667085]">Sources</dt>
                      <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">
                        {comp.source_count ?? 0}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#667085]">Announcements</dt>
                      <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">
                        {comp.collected_count ?? 0}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#667085]">Events</dt>
                      <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">
                        {comp.event_count ?? 0}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-[#667085]">Latest Activity</dt>
                      <dd className="mt-0.5 font-medium text-[#172033] tabular-nums">
                        {formatDate(comp.latest_activity_at, "No activity")}
                      </dd>
                    </div>
                  </dl>

                  <div className="mt-4 flex items-center justify-end gap-2 border-t border-[#E6EAF0] pt-3">
                    <Link
                      to={`/competitors/${comp.id}`}
                      className="inline-flex h-8 items-center gap-1 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs font-medium text-[#172033]"
                    >
                      View Details
                    </Link>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => openEditModal(comp)}
                    >
                      Edit
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => openDeleteModal(comp)}
                    >
                      {(comp.collected_count || 0) + (comp.event_count || 0) > 0
                        ? "Archive"
                        : "Delete"}
                    </Button>
                  </div>
                </Card>
              );
            })}
          </div>
        </>
      )}

      {/* Add / Edit Competitor Modal */}
      <CompetitorFormModal
        isOpen={isFormOpen}
        initialCompetitor={editingCompetitor}
        isSubmitting={isFormSubmitting}
        serverError={formServerError}
        onClose={() => {
          if (!isFormSubmitting) {
            setIsFormOpen(false);
            setEditingCompetitor(null);
          }
        }}
        onSubmit={handleFormSubmit}
      />

      {/* Confirm Delete / Archive Modal */}
      <ConfirmActionModal
        isOpen={Boolean(deletingCompetitor)}
        title={
          deletingCompetitor
            ? (deletingCompetitor.collected_count || 0) +
                (deletingCompetitor.event_count || 0) >
              0
              ? `Archive ${deletingCompetitor.name}?`
              : `Delete ${deletingCompetitor.name}?`
            : "Confirm action"
        }
        description={
          deletingCompetitor
            ? `Review what happens before confirming for "${deletingCompetitor.name}".`
            : ""
        }
        note={renderDeleteNote(deletingCompetitor)}
        confirmLabel={
          deletingCompetitor &&
          (deletingCompetitor.collected_count || 0) +
            (deletingCompetitor.event_count || 0) >
            0
            ? "Archive Competitor"
            : "Delete Competitor"
        }
        confirmVariant="danger"
        isSubmitting={isDeleting}
        error={deleteError}
        onCancel={() => {
          if (!isDeleting) {
            setDeletingCompetitor(null);
          }
        }}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
