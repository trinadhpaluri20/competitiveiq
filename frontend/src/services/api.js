import axios from "axios";

const rawBaseUrl = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";
export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, "");

/** Centralized Axios client targeting the CompetitorIQ FastAPI backend. */
export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
  headers: {
    "Content-Type": "application/json",
    Accept: "application/json",
  },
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
  (error) => Promise.reject(normalizeApiError(error))
);

/** Reusable Stage 4 backend API wrappers for Stages 5C-5F. */
export const api = {
  // System & Health
  getHealth: () => apiClient.get("/api/health").then((r) => r.data),
  getSystemStatus: () => apiClient.get("/api/system/status").then((r) => r.data),

  // Dashboard
  getDashboard: (params = {}) =>
    apiClient.get("/api/dashboard", { params }).then((r) => r.data),

  // Competitors
  listCompetitors: (params = {}) =>
    apiClient.get("/api/competitors", { params }).then((r) => r.data),
  getCompetitor: (id, params = {}) =>
    apiClient.get(`/api/competitors/${id}`, { params }).then((r) => r.data),
  createCompetitor: (payload) =>
    apiClient.post("/api/competitors", payload).then((r) => r.data),
  updateCompetitor: (id, payload) =>
    apiClient.put(`/api/competitors/${id}`, payload).then((r) => r.data),
  deleteCompetitor: (id, params = {}) =>
    apiClient.delete(`/api/competitors/${id}`, { params }).then((r) => r.data),

  // Competitor Sources
  addCompetitorSource: (competitorId, payload) =>
    apiClient
      .post(`/api/competitors/${competitorId}/sources`, payload)
      .then((r) => r.data),
  updateCompetitorSource: (competitorId, sourceId, payload) =>
    apiClient
      .put(`/api/competitors/${competitorId}/sources/${sourceId}`, payload)
      .then((r) => r.data),
  deleteCompetitorSource: (competitorId, sourceId) =>
    apiClient
      .delete(`/api/competitors/${competitorId}/sources/${sourceId}`)
      .then((r) => r.data),

  // Intelligence Events
  listEvents: (params = {}) =>
    apiClient.get("/api/intelligence/events", { params }).then((r) => r.data),

  // Stage 5E: AI Insights
  getInsights: (params = {}) =>
    apiClient.get("/api/insights", { params }).then((r) => r.data),
  analyzeInsights: (payload = {}) =>
    apiClient.post("/api/insights/analyze", payload, { timeout: 120000 }).then((r) => r.data),

  // Stage 5E: Competitor Comparison
  compareCompetitors: (payload) =>
    apiClient.post("/api/comparison", payload, { timeout: 120000 }).then((r) => r.data),

  // Stage 5E: Historical Timeline
  getTimeline: (params = {}) =>
    apiClient.get("/api/timeline", { params }).then((r) => r.data),
  getTimelineEventConnections: (eventId) =>
    apiClient
      .get(`/api/timeline/events/${eventId}/connections`, { timeout: 60000 })
      .then((r) => r.data),

  // Stage 5F: AI Intelligence Chat
  askChat: (payload) =>
    apiClient.post("/api/chat", payload, { timeout: 120000 }).then((r) => r.data),

  // Stage 5F: Reports & PDF Export
  listReports: (params = {}) =>
    apiClient.get("/api/reports", { params }).then((r) => r.data),
  generateReport: (payload) =>
    apiClient
      .post("/api/reports/generate", payload, { timeout: 120000 })
      .then((r) => r.data),
  getReport: (reportId) =>
    apiClient.get(`/api/reports/${reportId}`).then((r) => r.data),
  deleteReport: (reportId) =>
    apiClient.delete(`/api/reports/${reportId}`).then((r) => r.data),
  downloadReportPdf: (reportId) =>
    apiClient
      .get(`/api/reports/${reportId}/pdf`, { responseType: "blob", timeout: 60000 })
      .then((r) => r.data),

  // Stage 5F: Settings & System Health
  getSettings: () =>
    apiClient.get("/api/settings").then((r) => r.data),
  updateSettings: (payload) =>
    apiClient.put("/api/settings", payload).then((r) => r.data),
  getSystemStatus: () =>
    apiClient.get("/api/system/status").then((r) => r.data),

  // Stage 5G: MySQL Notifications
  listNotifications: (params = {}) =>
    apiClient.get("/api/notifications", { params }).then((r) => r.data),
  markNotificationRead: (notificationId) =>
    apiClient.post(`/api/notifications/${notificationId}/read`).then((r) => r.data),
  markAllNotificationsRead: () =>
    apiClient.post("/api/notifications/read-all").then((r) => r.data),

  // Monitoring
  getMonitoringStatus: () =>
    apiClient.get("/api/monitoring/status").then((r) => r.data),
  runMonitoring: (payload = {}) =>
    apiClient.post("/api/monitoring/run", payload, { timeout: 120000 }).then((r) => r.data),
};

export default apiClient;
