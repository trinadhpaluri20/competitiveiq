import { useCallback, useEffect, useState } from "react";
import { FileText } from "lucide-react";
import { ConfirmActionModal } from "../components/competitors";
import {
  ReportGeneratorCard,
  ReportPreviewCanvas,
  SavedReportsList,
} from "../components/reports";
import { Badge, CardSkeleton, PageHeader } from "../components/ui";
import { useWorkspace } from "../context/WorkspaceContext";
import { api } from "../services/api";
import { extractApiErrorMessage, toDateInputString } from "../utils/formatters";

export function ReportsPage() {
  const { refreshTick } = useWorkspace();

  const [competitors, setCompetitors] = useState([]);
  const [reports, setReports] = useState([]);
  const [activeReport, setActiveReport] = useState(null);

  // Generator state
  const [reportType, setReportType] = useState("competitor_overview");
  const [selectedCompetitorIds, setSelectedCompetitorIds] = useState([]);
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [customTitle, setCustomTitle] = useState("");

  // Archive filters
  const [archiveSearch, setArchiveSearch] = useState("");
  const [archiveType, setArchiveType] = useState("");
  const [archiveCompetitorId, setArchiveCompetitorId] = useState("");

  // UI states
  const [isLoadingArchive, setIsLoadingArchive] = useState(true);
  const [isLoadingPreview, setIsLoadingPreview] = useState(false);
  const [isGenerating, setIsGenerating] = useState(false);
  const [downloadingPdfId, setDownloadingPdfId] = useState(null);
  const [deleteTarget, setDeleteTarget] = useState(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const [error, setError] = useState("");

  const dateValidationError =
    startDate && endDate && startDate > endDate
      ? "Start date must be on or before end date."
      : "";

  const loadReportsArchive = useCallback(async () => {
    setIsLoadingArchive(true);
    try {
      const params = {};
      if (archiveType) {
        params.report_type = archiveType;
      }
      if (archiveCompetitorId) {
        params.competitor_id = Number(archiveCompetitorId);
      }
      if (archiveSearch.trim()) {
        params.search = archiveSearch.trim();
      }
      const data = await api.listReports(params);
      const list = data?.reports || [];
      setReports(list);
      return list;
    } catch (err) {
      setError(extractApiErrorMessage(err, "Unable to load saved reports."));
      return [];
    } finally {
      setIsLoadingArchive(false);
    }
  }, [archiveType, archiveCompetitorId, archiveSearch]);

  const handleSelectReport = useCallback(async (reportId) => {
    if (!reportId) {
      return;
    }
    setIsLoadingPreview(true);
    setError("");
    try {
      const detail = await api.getReport(reportId);
      setActiveReport(detail);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Unable to open selected report."));
    } finally {
      setIsLoadingPreview(false);
    }
  }, []);

  useEffect(() => {
    let active = true;
    api
      .listCompetitors({ include_inactive: false })
      .then((rows) => {
        if (active && Array.isArray(rows)) {
          setCompetitors(rows);
        }
      })
      .catch(() => {
        // Non-blocking
      });
    return () => {
      active = false;
    };
  }, [refreshTick]);

  useEffect(() => {
    let active = true;
    loadReportsArchive().then((list) => {
      if (active && list.length > 0 && !activeReport) {
        handleSelectReport(list[0].id);
      }
    });
    return () => {
      active = false;
    };
  }, [loadReportsArchive, refreshTick]);

  function handleToggleCompetitor(id) {
    setSelectedCompetitorIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  function handleSelectAllCompetitors() {
    if (selectedCompetitorIds.length === competitors.length) {
      setSelectedCompetitorIds([]);
    } else {
      setSelectedCompetitorIds(competitors.map((c) => c.id));
    }
  }

  function handleApplyPresetRange(presetKey) {
    if (presetKey === "all") {
      setStartDate("");
      setEndDate("");
      return;
    }
    const daysMap = { "7d": 7, "30d": 30, "90d": 90 };
    const days = daysMap[presetKey];
    if (!days) {
      return;
    }
    const end = new Date();
    const start = new Date(end.getTime() - days * 24 * 60 * 60 * 1000);
    setStartDate(toDateInputString(start));
    setEndDate(toDateInputString(end));
  }

  async function handleGenerateReport() {
    if (dateValidationError || isGenerating) {
      return;
    }
    setError("");
    setIsGenerating(true);
    try {
      const payload = {
        report_type: reportType,
        competitor_ids: selectedCompetitorIds,
      };
      if (customTitle.trim()) {
        payload.title = customTitle.trim();
      }
      if (startDate) {
        payload.start_date = `${startDate}T00:00:00Z`;
      }
      if (endDate) {
        payload.end_date = `${endDate}T23:59:59Z`;
      }
      const created = await api.generateReport(payload);
      setActiveReport(created);
      setCustomTitle("");
      await loadReportsArchive();
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to generate report."));
    } finally {
      setIsGenerating(false);
    }
  }

  async function handleDownloadPdf(report) {
    if (!report?.id) {
      return;
    }
    setDownloadingPdfId(report.id);
    setError("");
    try {
      const blob = await api.downloadReportPdf(report.id);
      const url = window.URL.createObjectURL(
        new Blob([blob], { type: "application/pdf" })
      );
      const link = document.createElement("a");
      link.href = url;
      link.download = `competitoriq-report-${report.id}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Unable to export PDF for this report."));
    } finally {
      setDownloadingPdfId(null);
    }
  }

  async function handleConfirmDelete() {
    if (!deleteTarget?.id) {
      return;
    }
    setIsDeleting(true);
    setDeleteError("");
    try {
      await api.deleteReport(deleteTarget.id);
      const deletedId = deleteTarget.id;
      setDeleteTarget(null);
      const refreshed = await loadReportsArchive();
      if (activeReport?.id === deletedId) {
        if (refreshed.length > 0) {
          await handleSelectReport(refreshed[0].id);
        } else {
          setActiveReport(null);
        }
      }
    } catch (err) {
      setDeleteError(extractApiErrorMessage(err, "Unable to delete selected report."));
    } finally {
      setIsDeleting(false);
    }
  }

  return (
    <div className="min-w-0 w-full space-y-6">
      <PageHeader
        title="Reports"
        description="Generate, store, review, and export structured competitive intelligence reports to PDF."
        badge={
          <Badge variant="neutral" className="tabular-nums">
            <FileText className="h-3 w-3" strokeWidth={1.75} />
            {reports.length} Saved
          </Badge>
        }
      />

      <ReportGeneratorCard
        competitors={competitors}
        reportType={reportType}
        selectedCompetitorIds={selectedCompetitorIds}
        startDate={startDate}
        endDate={endDate}
        customTitle={customTitle}
        dateValidationError={dateValidationError}
        isGenerating={isGenerating}
        onReportTypeChange={setReportType}
        onToggleCompetitor={handleToggleCompetitor}
        onSelectAllCompetitors={handleSelectAllCompetitors}
        onStartDateChange={setStartDate}
        onEndDateChange={setEndDate}
        onApplyPresetRange={handleApplyPresetRange}
        onCustomTitleChange={setCustomTitle}
        onGenerate={handleGenerateReport}
      />

      {error ? (
        <div
          role="alert"
          className="rounded-xl border border-[#B42318]/25 bg-[#B42318]/5 px-4 py-3 text-xs text-[#B42318]"
        >
          {error}
        </div>
      ) : null}

      <div className="grid min-w-0 grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="min-w-0 lg:col-span-4">
          {isLoadingArchive && reports.length === 0 ? (
            <CardSkeleton lines={5} />
          ) : (
            <SavedReportsList
              reports={reports}
              competitors={competitors}
              activeReportId={activeReport?.id || null}
              search={archiveSearch}
              filterType={archiveType}
              filterCompetitorId={archiveCompetitorId}
              downloadingPdfId={downloadingPdfId}
              onSearchChange={setArchiveSearch}
              onFilterTypeChange={setArchiveType}
              onFilterCompetitorChange={setArchiveCompetitorId}
              onSelectReport={handleSelectReport}
              onDownloadPdf={handleDownloadPdf}
              onRequestDelete={(rep) => {
                setDeleteError("");
                setDeleteTarget(rep);
              }}
            />
          )}
        </div>

        <div className="min-w-0 lg:col-span-8">
          {isGenerating || isLoadingPreview ? (
            <div className="space-y-4">
              <CardSkeleton lines={4} />
              <CardSkeleton lines={8} />
            </div>
          ) : (
            <ReportPreviewCanvas
              report={activeReport}
              isDownloadingPdf={Boolean(activeReport && downloadingPdfId === activeReport.id)}
              onDownloadPdf={handleDownloadPdf}
              onRequestDelete={(rep) => {
                setDeleteError("");
                setDeleteTarget(rep);
              }}
            />
          )}
        </div>
      </div>

      <ConfirmActionModal
        isOpen={Boolean(deleteTarget)}
        title="Delete saved report?"
        description={`This will permanently remove "${deleteTarget?.title || ""}" from the saved reports archive.`}
        note="Deleting a report never deletes underlying competitor events or Hindsight Cloud memories."
        confirmLabel="Delete Report"
        confirmVariant="danger"
        isSubmitting={isDeleting}
        error={deleteError}
        onCancel={() => {
          if (!isDeleting) {
            setDeleteTarget(null);
            setDeleteError("");
          }
        }}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
