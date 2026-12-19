import axios from "axios";

const rawBaseUrl = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";
export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, "");

const ADMIN_KEY_SESSION_STORAGE = "competitoriq_admin_key";
let adminKeyPromptHandler = null;
let inFlightAdminPromptPromise = null;
let inFlightAdminAuthSession = null;

/** Register an interactive UI callback invoked on demand when a 401 admin key prompt is needed. */
export function registerAdminKeyPromptHandler(handler) {
  adminKeyPromptHandler = handler;
  return () => {
    if (adminKeyPromptHandler === handler) {
      adminKeyPromptHandler = null;
    }
  };
}

export function getSessionAdminKey() {
  if (typeof window === "undefined" || !window.sessionStorage) {
    return "";
  }
  try {
    return (window.sessionStorage.getItem(ADMIN_KEY_SESSION_STORAGE) || "").trim();
  } catch {
    return "";
  }
}

export function setSessionAdminKey(key) {
  if (typeof window === "undefined" || !window.sessionStorage) {
    return;
  }
  try {
    const cleaned = (key || "").trim();
    if (cleaned) {
      window.sessionStorage.setItem(ADMIN_KEY_SESSION_STORAGE, cleaned);
    } else {
      window.sessionStorage.removeItem(ADMIN_KEY_SESSION_STORAGE);
    }
  } catch {
    // Ignore storage quota/privacy mode errors safely.
  }
}

export function clearSessionAdminKey() {
  if (typeof window === "undefined" || !window.sessionStorage) {
    return;
  }
  try {
    window.sessionStorage.removeItem(ADMIN_KEY_SESSION_STORAGE);
  } catch {
    // Ignore storage errors safely.
  }
}

function extractSentAdminKey(config) {
  if (!config?.headers) {
    return "";
  }
  if (typeof config.headers.get === "function") {
    return String(
      config.headers.get("X-Admin-Key") || config.headers.get("x-admin-key") || ""
    ).trim();
  }
  return String(
    config.headers["X-Admin-Key"] || config.headers["x-admin-key"] || ""
  ).trim();
}

function buildAdminRetryConfig(config, adminKey) {
  const baseHeaders =
    config.headers && typeof config.headers.toJSON === "function"
      ? { ...config.headers.toJSON() }
      : { ...(config.headers || {}) };
  delete baseHeaders["x-admin-key"];
  baseHeaders["X-Admin-Key"] = adminKey;
  return {
    ...config,
    _adminRetried: true,
    _skipAdminPrompt: true,
    headers: baseHeaders,
  };
}

export function requestAdminKeyOnDemand(errorMessage = "") {
  if (inFlightAdminPromptPromise) {
    return inFlightAdminPromptPromise;
  }

  const createPromptPromise = () => {
    if (typeof adminKeyPromptHandler === "function") {
      return new Promise((resolve) => {
        adminKeyPromptHandler({ errorMessage, resolve });
      });
    }
    if (typeof window !== "undefined" && typeof window.prompt === "function") {
      const value = window.prompt(
        errorMessage || "Enter backend Administrator Key (stored in sessionStorage only):"
      );
      return Promise.resolve(value ? value.trim() : null);
    }
    return Promise.resolve(null);
  };

  inFlightAdminPromptPromise = Promise.resolve(createPromptPromise()).finally(() => {
    inFlightAdminPromptPromise = null;
  });
  return inFlightAdminPromptPromise;
}

function startAdminAuthSession(primaryConfig, initialHint) {
  if (inFlightAdminAuthSession) {
    return inFlightAdminAuthSession;
  }

  let active = true;
  let settleWaiters;
  const waitersPromise = new Promise((resolveWaiters) => {
    settleWaiters = resolveWaiters;
  });

  let resolveOwner;
  let rejectOwner;
  const ownerPromise = new Promise((resolve, reject) => {
    resolveOwner = resolve;
    rejectOwner = reject;
  });

  const cleanupSharedState = () => {
    if (inFlightAdminAuthSession?.waitersPromise === waitersPromise) {
      inFlightAdminAuthSession = null;
    }
    if (inFlightAdminPromptPromise === waitersPromise) {
      inFlightAdminPromptPromise = null;
    }
  };

  const cancel = () => {
    if (!active) {
      return;
    }
    active = false;
    clearSessionAdminKey();
    cleanupSharedState();
    const cancelError = {
      status: 401,
      code: "admin_auth_required",
      message: "Administrator key required to perform this action.",
    };
    settleWaiters({ authorized: false, error: cancelError });
    rejectOwner(cancelError);
  };

  const submitKey = async (rawKey) => {
    const candidateKey = (rawKey || "").trim();
    if (!candidateKey) {
      return {
        ok: false,
        retryable: true,
        errorMessage: "Enter a valid administrator key to continue.",
      };
    }
    if (!active) {
      return { ok: false, retryable: false };
    }

    try {
      const response = await apiClient.request(
        buildAdminRetryConfig(primaryConfig, candidateKey)
      );
      if (!active) {
        return { ok: false, retryable: false };
      }
      active = false;
      setSessionAdminKey(candidateKey);
      cleanupSharedState();
      settleWaiters({ authorized: true, key: candidateKey });
      resolveOwner(response);
      return { ok: true, retryable: false };
    } catch (retryError) {
      const retryStatus = retryError?.status ?? retryError?.response?.status ?? null;
      if (retryStatus === 401) {
        clearSessionAdminKey();
        if (!active) {
          return { ok: false, retryable: false };
        }
        return {
          ok: false,
          retryable: true,
          errorMessage: "Incorrect admin key. Please try again.",
        };
      }

      active = false;
      const keyPassedAuth = retryStatus !== null && retryStatus !== 422;
      if (keyPassedAuth) {
        setSessionAdminKey(candidateKey);
      }
      cleanupSharedState();
      const normalized =
        retryError &&
        typeof retryError === "object" &&
        "message" in retryError &&
        "code" in retryError
          ? retryError
          : normalizeApiError(retryError);

      if (keyPassedAuth) {
        settleWaiters({ authorized: true, key: candidateKey });
      } else {
        settleWaiters({ authorized: false, error: normalized });
      }
      rejectOwner(normalized);
      return { ok: false, retryable: false };
    }
  };

  const dispatchPrompt = (hint, remainingLegacyAttempts = 3) => {
    if (!active) {
      return;
    }
    if (typeof adminKeyPromptHandler === "function") {
      let legacyResolved = false;
      const legacyResolve = async (value) => {
        if (legacyResolved || !active) {
          return;
        }
        legacyResolved = true;
        if (!value) {
          cancel();
          return;
        }
        const result = await submitKey(value);
        if (!result.ok && result.retryable) {
          if (remainingLegacyAttempts > 1) {
            dispatchPrompt(
              result.errorMessage || "Incorrect admin key. Please try again.",
              remainingLegacyAttempts - 1
            );
          } else {
            cancel();
          }
        }
      };

      adminKeyPromptHandler({
        errorMessage: hint,
        submitKey,
        cancel,
        resolve: legacyResolve,
      });
      return;
    }

    if (typeof window !== "undefined" && typeof window.prompt === "function") {
      const value = window.prompt(
        hint || "Enter backend Administrator Key (stored in sessionStorage only):"
      );
      if (!value || !value.trim()) {
        cancel();
        return;
      }
      void submitKey(value).then((result) => {
        if (!result.ok && result.retryable) {
          if (remainingLegacyAttempts > 1) {
            dispatchPrompt(
              result.errorMessage || "Incorrect admin key. Please try again.",
              remainingLegacyAttempts - 1
            );
          } else {
            cancel();
          }
        }
      });
      return;
    }

    cancel();
  };

  inFlightAdminPromptPromise = waitersPromise;
  inFlightAdminAuthSession = {
    waitersPromise,
    ownerPromise,
    submitKey,
    cancel,
  };

  dispatchPrompt(initialHint);
  return inFlightAdminAuthSession;
}

/** Centralized Axios client targeting the CompetitorIQ FastAPI backend. */
export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
  headers: {
    "Content-Type": "application/json",
    Accept: "application/json",
  },
});

// Attach X-Admin-Key strictly on explicitly flagged admin requests only.
apiClient.interceptors.request.use((config) => {
  if (config.adminProtected) {
    const key = getSessionAdminKey();
    if (key) {
      config.headers = config.headers || {};
      config.headers["X-Admin-Key"] = key;
    }
  }
  return config;
});

/** Normalize Axios/HTTP errors into safe, user-readable error objects. */
export function normalizeApiError(error) {
  if (axios.isAxiosError(error)) {
    const status = error.response?.status ?? null;
    const payload = error.response?.data;
    const detail =
      typeof payload?.detail === "string"
        ? payload.detail
        : Array.isArray(payload?.detail)
          ? payload.detail.map((item) => item?.msg || JSON.stringify(item)).join("; ")
          : error.message || "Request failed";

    return {
      status,
      code: payload?.error || error.code || "api_error",
      message: detail,
    };
  }

  return {
    status: null,
    code: "unexpected_error",
    message: error instanceof Error ? error.message : "An unexpected error occurred.",
  };
}

apiClient.interceptors.response.use(
  (response) => response,
  async (error) => {
    const config = error?.config;
    if (
      axios.isAxiosError(error) &&
      error.response?.status === 401 &&
      config?.adminProtected &&
      !config._adminRetried &&
      !config._skipAdminPrompt &&
      !config.skipAdminPrompt
    ) {
      const sentKey = extractSentAdminKey(config);
      const currentStoredKey = getSessionAdminKey();

      // If another request already validated and stored a newer key while this request
      // was in flight, retry cleanly using that verified key without prompting again.
      if (currentStoredKey && currentStoredKey !== sentKey) {
        return apiClient.request(buildAdminRetryConfig(config, currentStoredKey));
      }

      if (sentKey && sentKey === currentStoredKey) {
        clearSessionAdminKey();
      }

      if (inFlightAdminAuthSession) {
        const outcome = await inFlightAdminAuthSession.waitersPromise;
        if (outcome?.authorized && outcome?.key) {
          return apiClient.request(buildAdminRetryConfig(config, outcome.key));
        }
        return Promise.reject(
          outcome?.error || {
            status: 401,
            code: "admin_auth_required",
            message: "Administrator key required to perform this action.",
          }
        );
      }

      const promptHint = sentKey
        ? "Incorrect admin key. Please try again."
        : "Enter the administrator key to authorize this administrative operation.";

      const session = startAdminAuthSession(config, promptHint);
      return session.ownerPromise;
    }

    if (
      axios.isAxiosError(error) &&
      error.response?.status === 401 &&
      config?.adminProtected
    ) {
      const sentKey = extractSentAdminKey(config);
      const currentStoredKey = getSessionAdminKey();
      if (!currentStoredKey || sentKey === currentStoredKey) {
        clearSessionAdminKey();
      }
    }

    return Promise.reject(normalizeApiError(error));
  }
);

/** Reusable Stage 4 backend API wrappers with Stage 6B admin-key request isolation. */
export const api = {
  // System & Health (Public Read-Only)
  getHealth: () => apiClient.get("/api/health").then((r) => r.data),
  getSystemStatus: () => apiClient.get("/api/system/status").then((r) => r.data),

  // Dashboard (Public Read-Only)
  getDashboard: (params = {}) =>
    apiClient.get("/api/dashboard", { params }).then((r) => r.data),

  // Competitors (GET public; writes admin-protected)
  listCompetitors: (params = {}) =>
    apiClient.get("/api/competitors", { params }).then((r) => r.data),
  getCompetitor: (id, params = {}) =>
    apiClient.get(`/api/competitors/${id}`, { params }).then((r) => r.data),
  createCompetitor: (payload) =>
    apiClient
      .post("/api/competitors", payload, { adminProtected: true })
      .then((r) => r.data),
  updateCompetitor: (id, payload) =>
    apiClient
      .put(`/api/competitors/${id}`, payload, { adminProtected: true })
      .then((r) => r.data),
  deleteCompetitor: (id, params = {}) =>
    apiClient
      .delete(`/api/competitors/${id}`, { params, adminProtected: true })
      .then((r) => r.data),

  // Competitor Sources (admin-protected)
  addCompetitorSource: (competitorId, payload) =>
    apiClient
      .post(`/api/competitors/${competitorId}/sources`, payload, { adminProtected: true })
      .then((r) => r.data),
  updateCompetitorSource: (competitorId, sourceId, payload) =>
    apiClient
      .put(`/api/competitors/${competitorId}/sources/${sourceId}`, payload, {
        adminProtected: true,
      })
      .then((r) => r.data),
  deleteCompetitorSource: (competitorId, sourceId) =>
    apiClient
      .delete(`/api/competitors/${competitorId}/sources/${sourceId}`, {
        adminProtected: true,
      })
      .then((r) => r.data),

  // Intelligence Events (Public Read-Only)
  listEvents: (params = {}) =>
    apiClient.get("/api/intelligence/events", { params }).then((r) => r.data),

  // Stage 5E: AI Insights (GET public; /analyze admin-protected)
  getInsights: (params = {}) =>
    apiClient.get("/api/insights", { params }).then((r) => r.data),
  analyzeInsights: (payload = {}) =>
    apiClient
      .post("/api/insights/analyze", payload, { timeout: 120000, adminProtected: true })
      .then((r) => r.data),

  // Stage 5E: Competitor Comparison (Public Option A - rate limited server-side, NO admin key)
  compareCompetitors: (payload) =>
    apiClient.post("/api/comparison", payload, { timeout: 120000 }).then((r) => r.data),

  // Stage 5E / 6C: Historical Timeline & Deterministic Patterns (Public Read-Only)
  getTimeline: (params = {}) =>
    apiClient.get("/api/timeline", { params }).then((r) => r.data),
  getTimelinePatterns: (params = {}) =>
    apiClient.get("/api/timeline/patterns", { params, timeout: 60000 }).then((r) => r.data),
  getTimelineEventConnections: (eventId) =>
    apiClient
      .get(`/api/timeline/events/${eventId}/connections`, { timeout: 60000 })
      .then((r) => r.data),

  // Stage 5F: AI Intelligence Chat (Public Option A - rate limited server-side, NO admin key)
  askChat: (payload) =>
    apiClient.post("/api/chat", payload, { timeout: 120000 }).then((r) => r.data),

  // Stage 5F: Reports & PDF Export (GET/PDF public; generate/delete admin-protected)
  listReports: (params = {}) =>
    apiClient.get("/api/reports", { params }).then((r) => r.data),
  generateReport: (payload) =>
    apiClient
      .post("/api/reports/generate", payload, { timeout: 120000, adminProtected: true })
      .then((r) => r.data),
  getReport: (reportId) =>
    apiClient.get(`/api/reports/${reportId}`).then((r) => r.data),
  deleteReport: (reportId) =>
    apiClient
      .delete(`/api/reports/${reportId}`, { adminProtected: true })
      .then((r) => r.data),
  downloadReportPdf: (reportId) =>
    apiClient
      .get(`/api/reports/${reportId}/pdf`, { responseType: "blob", timeout: 60000 })
      .then((r) => r.data),

  // Stage 5F: Settings & System Health (GET public; PUT admin-protected)
  getSettings: () =>
    apiClient.get("/api/settings").then((r) => r.data),
  updateSettings: (payload) =>
    apiClient
      .put("/api/settings", payload, { adminProtected: true })
      .then((r) => r.data),
  getSystemStatus: () =>
    apiClient.get("/api/system/status").then((r) => r.data),

  // Stage 5G: MySQL Notifications (GET public; read actions admin-protected)
  listNotifications: (params = {}) =>
    apiClient.get("/api/notifications", { params }).then((r) => r.data),
  markNotificationRead: (notificationId, { promptForKey = true } = {}) =>
    apiClient
      .post(`/api/notifications/${notificationId}/read`, undefined, {
        adminProtected: true,
        skipAdminPrompt: !promptForKey,
      })
      .then((r) => r.data),
  markAllNotificationsRead: () =>
    apiClient
      .post("/api/notifications/read-all", undefined, { adminProtected: true })
      .then((r) => r.data),

  // Monitoring (status public; manual run admin-protected)
  getMonitoringStatus: () =>
    apiClient.get("/api/monitoring/status").then((r) => r.data),
  runMonitoring: (payload = {}) =>
    apiClient
      .post("/api/monitoring/run", payload, { timeout: 120000, adminProtected: true })
      .then((r) => r.data),
};

export default apiClient;
