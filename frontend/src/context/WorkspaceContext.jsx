import { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import { setFormattingPreferences } from "../utils/formatters";

const WorkspaceContext = createContext(null);

export const DATE_RANGE_OPTIONS = [
  { value: "7d", label: "Last 7 days" },
  { value: "30d", label: "Last 30 days" },
  { value: "90d", label: "Last 90 days" },
  { value: "all", label: "All time" },
];

export function WorkspaceProvider({ children }) {
  const [globalSearch, setGlobalSearch] = useState("");
  const [dateRange, setDateRange] = useState("30d");
  const [refreshTick, setRefreshTick] = useState(0);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [appSettings, setAppSettings] = useState(null);
  const userTouchedDateRangeRef = useRef(false);

  const handleSetDateRange = useCallback((nextRange) => {
    userTouchedDateRangeRef.current = true;
    setDateRange(nextRange);
  }, []);

  const applySettingsPreferences = useCallback((settingsPayload, forceRange = false) => {
    if (!settingsPayload) {
      return;
    }
    setAppSettings(settingsPayload);
    const general = settingsPayload.general;
    if (general) {
      setFormattingPreferences({
        dateFormat: general.date_format,
        timezone: general.timezone,
      });
      if (general.app_name && typeof document !== "undefined") {
        document.title = `${general.app_name} — Competitive Intelligence`;
      }
      if (
        general.default_dashboard_date_range &&
        (forceRange || !userTouchedDateRangeRef.current)
      ) {
        setDateRange(general.default_dashboard_date_range);
      }
    }
  }, []);

  useEffect(() => {
    let active = true;
    api
      .getSettings()
      .then((data) => {
        if (active && data) {
          applySettingsPreferences(data, false);
        }
      })
      .catch(() => {
        // Silent fallback to built-in UI defaults if backend is still starting.
      });
    return () => {
      active = false;
    };
  }, [applySettingsPreferences]);

  const triggerRefresh = useCallback(() => {
    setIsRefreshing(true);
    setRefreshTick((prev) => prev + 1);
    window.setTimeout(() => setIsRefreshing(false), 350);
  }, []);

  return (
    <WorkspaceContext.Provider
      value={{
        globalSearch,
        setGlobalSearch,
        dateRange,
        setDateRange: handleSetDateRange,
        refreshTick,
        isRefreshing,
        triggerRefresh,
        appSettings,
        applySettingsPreferences,
      }}
    >
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace() {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    throw new Error("useWorkspace must be used inside WorkspaceProvider.");
  }
  return ctx;
}
