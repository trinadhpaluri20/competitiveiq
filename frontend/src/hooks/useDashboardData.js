import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../services/api";
import { getDateRangeBounds } from "../utils/formatters";

/**
 * Fetches live dashboard metrics, monitoring status, and system health
 * cleanly separated from presentation components.
 */
export function useDashboardData({ dateRange, refreshTick }) {
  const [dashboard, setDashboard] = useState(null);
  const [monitoringStatus, setMonitoringStatus] = useState(null);
  const [systemStatus, setSystemStatus] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [error, setError] = useState(null);
  const [lastFetchedAt, setLastFetchedAt] = useState(null);
  const hasLoadedOnceRef = useRef(false);

  const loadData = useCallback(async (isManualRefresh = false) => {
    if (hasLoadedOnceRef.current && isManualRefresh) {
      setIsRefreshing(true);
    } else if (!hasLoadedOnceRef.current) {
      setIsLoading(true);
    }
    setError(null);

    const bounds = getDateRangeBounds(dateRange);
    const [dashRes, monRes, sysRes] = await Promise.allSettled([
      api.getDashboard({ recent_limit: 8, ...bounds }),
      api.getMonitoringStatus(),
      api.getSystemStatus(),
    ]);

    if (dashRes.status === "fulfilled") {
      setDashboard(dashRes.value);
      hasLoadedOnceRef.current = true;
      setLastFetchedAt(new Date());
    } else {
      const errObj = dashRes.reason;
      setError(errObj?.message || "Unable to load dashboard analytics from backend.");
    }

    if (monRes.status === "fulfilled") {
      setMonitoringStatus(monRes.value);
    }
    if (sysRes.status === "fulfilled") {
      setSystemStatus(sysRes.value);
    }

    setIsLoading(false);
    setIsRefreshing(false);
  }, [dateRange]);

  useEffect(() => {
    loadData(hasLoadedOnceRef.current);
  }, [loadData, refreshTick]);

  const refresh = useCallback(() => {
    return loadData(true);
  }, [loadData]);

  return {
    dashboard,
    monitoringStatus,
    systemStatus,
    isLoading,
    isRefreshing,
    error,
    lastFetchedAt,
    refresh,
  };
}
