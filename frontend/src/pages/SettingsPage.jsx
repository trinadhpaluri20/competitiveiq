import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Save, SlidersHorizontal } from "lucide-react";
import {
  AiAndHindsightSettingsCard,
  MonitoringAndSourceCard,
  SystemHealthGrid,
} from "../components/settings";
import { Badge, Button, Card, CardContent, CardDescription, CardHeader, CardTitle, CardSkeleton, PageHeader } from "../components/ui";
import { DATE_RANGE_OPTIONS, useWorkspace } from "../context/WorkspaceContext";
import { api } from "../services/api";
import {
  DATE_FORMAT_OPTIONS,
  TIMEZONE_OPTIONS,
  extractApiErrorMessage,
  formatDateTime,
} from "../utils/formatters";

export function SettingsPage() {
  const { refreshTick, triggerRefresh, applySettingsPreferences } = useWorkspace();

  const [settingsData, setSettingsData] = useState(null);
  const [systemStatus, setSystemStatus] = useState(null);

  // Editable form state
  const [appName, setAppName] = useState("CompetitorIQ");
  const [dateFormat, setDateFormat] = useState("medium");
  const [defaultDateRange, setDefaultDateRange] = useState("30d");
  const [timezone, setTimezone] = useState("local");
  const [monitoringEnabled, setMonitoringEnabled] = useState(true);
  const [intervalMinutes, setIntervalMinutes] = useState("60");
  const [maxItemsToExtract, setMaxItemsToExtract] = useState("3");
  const [chatReflectEnabled, setChatReflectEnabled] = useState(true);

  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshingHealth, setIsRefreshingHealth] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isRunningManual, setIsRunningManual] = useState(false);
  const [manualMessage, setManualMessage] = useState("");
  const [saveMessage, setSaveMessage] = useState("");
  const [error, setError] = useState("");

  const syncFormFromResponse = useCallback(
    (cfg) => {
      if (!cfg) {
        return;
      }
      setSettingsData(cfg);
      setAppName(cfg.general?.app_name || "CompetitorIQ");
      setDateFormat(cfg.general?.date_format || "medium");
      setDefaultDateRange(cfg.general?.default_dashboard_date_range || "30d");
      setTimezone(cfg.general?.timezone || "local");
      setMonitoringEnabled(Boolean(cfg.monitoring?.enabled));
      setIntervalMinutes(String(cfg.monitoring?.interval_minutes ?? 60));
      setMaxItemsToExtract(String(cfg.monitoring?.max_items_to_extract ?? 3));
      setChatReflectEnabled(Boolean(cfg.ai?.chat_reflect_enabled));
      applySettingsPreferences(cfg, false);
    },
    [applySettingsPreferences]
  );

  const loadAll = useCallback(async () => {
    setIsLoading(true);
    setError("");
    try {
      const [cfgRes, sysRes] = await Promise.all([
        api.getSettings(),
        api.getSystemStatus(),
      ]);
      syncFormFromResponse(cfgRes);
      setSystemStatus(sysRes);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Unable to load system configuration from backend."));
    } finally {
      setIsLoading(false);
    }
  }, [syncFormFromResponse]);

  useEffect(() => {
    loadAll();
  }, [loadAll, refreshTick]);

  async function handleRefreshStatusOnly() {
    setIsRefreshingHealth(true);
    setError("");
    try {
      const [cfgRes, sysRes] = await Promise.all([
        api.getSettings(),
        api.getSystemStatus(),
      ]);
      syncFormFromResponse(cfgRes);
      setSystemStatus(sysRes);
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to refresh live subsystem health."));
    } finally {
      setIsRefreshingHealth(false);
    }
  }

  async function handleSaveSettings(event) {
    event?.preventDefault();
    setSaveMessage("");
    setError("");

    const parsedInterval = Number(intervalMinutes);
    if (!Number.isInteger(parsedInterval) || parsedInterval < 1 || parsedInterval > 10080) {
      setError("Monitoring interval must be a whole number between 1 and 10,080 minutes.");
      return;
    }
    const parsedMax = Number(maxItemsToExtract);
    if (!Number.isInteger(parsedMax) || parsedMax < 1 || parsedMax > 100) {
      setError("Max extractions per run must be a whole number between 1 and 100.");
      return;
    }
    if (!appName.trim()) {
      setError("Application name cannot be empty.");
      return;
    }

    setIsSaving(true);
    try {
      const updated = await api.updateSettings({
        app_name: appName.trim(),
        date_format: dateFormat,
        default_dashboard_date_range: defaultDateRange,
        timezone,
        monitoring_enabled: monitoringEnabled,
        monitoring_interval_minutes: parsedInterval,
        monitoring_max_items_to_extract: parsedMax,
        chat_reflect_enabled: chatReflectEnabled,
      });
      syncFormFromResponse(updated);
      applySettingsPreferences(updated, true);
      setSaveMessage(
        "Settings saved cleanly and synchronized with the APScheduler monitoring job."
      );
      triggerRefresh();
    } catch (err) {
      setError(extractApiErrorMessage(err, "Failed to update settings."));
    } finally {
      setIsSaving(false);
    }
  }

  async function handleRunManualMonitoring() {
    setIsRunningManual(true);
    setManualMessage("");
    setError("");
    try {
      const summary = await api.runMonitoring({});
      setManualMessage(
        `Monitoring run completed (${summary.status}): ${summary.sources_checked} sources checked, ${summary.items_collected} new items, ${summary.events_saved} saved.`
      );
      await handleRefreshStatusOnly();
    } catch (err) {
      setError(extractApiErrorMessage(err, "Unable to execute manual monitoring run."));
    } finally {
      setIsRunningManual(false);
    }
  }

  return (
    <div className="min-w-0 w-full space-y-6">
      <PageHeader
        title="Settings"
        description="Manage workspace preferences, automatic APScheduler intervals, AI/Hindsight visibility, and subsystem health."
        badge={
          settingsData?.settings_persisted_at ? (
            <Badge variant="neutral" className="tabular-nums">
              Saved {formatDateTime(settingsData.settings_persisted_at)}
            </Badge>
          ) : null
        }
        actions={
          <Button
            type="button"
            variant="primary"
            size="md"
            onClick={handleSaveSettings}
            disabled={isLoading || isSaving}
          >
            <Save className="h-4 w-4" strokeWidth={1.75} />
            {isSaving ? "Saving..." : "Save Settings"}
          </Button>
        }
      />

      {error ? (
        <div
          role="alert"
          className="rounded-xl border border-[#B42318]/25 bg-[#B42318]/5 px-4 py-3 text-xs text-[#B42318]"
        >
          {error}
        </div>
      ) : null}

      {saveMessage ? (
        <div className="flex items-center gap-2 rounded-xl border border-[#16A37A]/25 bg-[#16A37A]/10 px-4 py-3 text-xs text-[#172033]">
          <CheckCircle2 className="h-4 w-4 shrink-0 text-[#16A37A]" strokeWidth={1.75} />
          <span>{saveMessage}</span>
        </div>
      ) : null}

      {isLoading ? (
        <div className="space-y-4">
          <CardSkeleton lines={5} />
          <CardSkeleton lines={4} />
        </div>
      ) : (
        <form onSubmit={handleSaveSettings} className="space-y-6">
          {/* 1. Database & System Health */}
          <SystemHealthGrid
            systemStatus={systemStatus}
            monitoringSettings={settingsData?.monitoring}
            isRefreshing={isRefreshingHealth}
            onRefreshStatus={handleRefreshStatusOnly}
          />

          {/* 2. General Workspace Settings */}
          <Card>
            <CardHeader className="border-b border-[#E6EAF0] pb-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <SlidersHorizontal className="h-4 w-4 text-[#4F46E5]" strokeWidth={1.75} />
                  <CardTitle>General &amp; Display Settings</CardTitle>
                </div>
                <Badge variant="neutral">
                  {settingsData?.general?.default_monitoring_interval_display || "Every 60 minutes"}
                </Badge>
              </div>
              <CardDescription>
                Active formatting, timezone, and default dashboard scope applied across CompetitorIQ
              </CardDescription>
            </CardHeader>

            <CardContent className="grid grid-cols-1 gap-4 p-5 md:grid-cols-2 xl:grid-cols-4">
              <div>
                <label
                  htmlFor="settings-app-name"
                  className="mb-1.5 block text-xs font-semibold text-[#172033]"
                >
                  Application Name
                </label>
                <input
                  id="settings-app-name"
                  name="appName"
                  type="text"
                  maxLength={60}
                  autoComplete="off"
                  value={appName}
                  onChange={(e) => setAppName(e.target.value)}
                  className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
                />
              </div>

              <div>
                <label
                  htmlFor="settings-date-format"
                  className="mb-1.5 block text-xs font-semibold text-[#172033]"
                >
                  Date Display Preference
                </label>
                <select
                  id="settings-date-format"
                  name="dateFormat"
                  value={dateFormat}
                  onChange={(e) => setDateFormat(e.target.value)}
                  className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none cursor-pointer"
                >
                  {DATE_FORMAT_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="settings-default-range"
                  className="mb-1.5 block text-xs font-semibold text-[#172033]"
                >
                  Default Dashboard Date Range
                </label>
                <select
                  id="settings-default-range"
                  name="defaultDateRange"
                  value={defaultDateRange}
                  onChange={(e) => setDefaultDateRange(e.target.value)}
                  className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none cursor-pointer"
                >
                  {DATE_RANGE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label
                  htmlFor="settings-timezone"
                  className="mb-1.5 block text-xs font-semibold text-[#172033]"
                >
                  Timezone Display Preference
                </label>
                <select
                  id="settings-timezone"
                  name="timezone"
                  value={timezone}
                  onChange={(e) => setTimezone(e.target.value)}
                  className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none cursor-pointer"
                >
                  {TIMEZONE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
            </CardContent>
          </Card>

          {/* 3. Monitoring Scheduler & Source Shortcut */}
          <MonitoringAndSourceCard
            monitoring={settingsData?.monitoring}
            formEnabled={monitoringEnabled}
            formInterval={intervalMinutes}
            formMaxItems={maxItemsToExtract}
            isRunningManual={isRunningManual}
            manualMessage={manualMessage}
            onToggleEnabled={setMonitoringEnabled}
            onIntervalChange={setIntervalMinutes}
            onMaxItemsChange={setMaxItemsToExtract}
            onRunManualMonitoring={handleRunManualMonitoring}
          />

          {/* 4. AI & Hindsight Settings */}
          <AiAndHindsightSettingsCard
            ai={settingsData?.ai}
            hindsight={settingsData?.hindsight}
            chatReflectEnabled={chatReflectEnabled}
            onToggleChatReflect={setChatReflectEnabled}
          />
        </form>
      )}
    </div>
  );
}
