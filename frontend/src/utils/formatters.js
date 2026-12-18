/** Date, category, and status formatting helpers for CompetitorIQ UI. */

let activeDateFormat = "medium";
let activeTimezone = "local";

export function setFormattingPreferences({ dateFormat, timezone } = {}) {
  if (dateFormat) {
    activeDateFormat = dateFormat;
  }
  if (timezone) {
    activeTimezone = timezone;
  }
}

export const DATE_FORMAT_OPTIONS = [
  { value: "medium", label: "Medium (Dec 17, 2026)" },
  { value: "iso", label: "ISO (2026-12-17)" },
  { value: "long", label: "Long (December 17, 2026)" },
];

export const TIMEZONE_OPTIONS = [
  { value: "local", label: "Browser Local Time" },
  { value: "UTC", label: "UTC" },
  { value: "Asia/Kolkata", label: "IST (Asia/Kolkata)" },
  { value: "America/New_York", label: "ET (America/New_York)" },
  { value: "Europe/London", label: "UK (Europe/London)" },
];

export const REPORT_TYPE_OPTIONS = [
  { value: "competitor_overview", label: "Competitor Overview" },
  { value: "historical_activity", label: "Historical Activity" },
  { value: "product_launches", label: "Product Launches" },
  { value: "feature_developments", label: "Feature Developments" },
  { value: "pricing_changes", label: "Pricing Changes" },
  { value: "competitor_comparison", label: "Competitor Comparison" },
  { value: "market_trends", label: "Market Trends" },
  { value: "business_opportunities", label: "Business Opportunities" },
  { value: "competitive_risks", label: "Competitive Risks" },
];

function _resolveTzOption() {
  return activeTimezone && activeTimezone !== "local" ? activeTimezone : undefined;
}

function _formatIsoInTz(date, includeTime) {
  const tz = _resolveTzOption();
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: tz,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      ...(includeTime ? { hour: "2-digit", minute: "2-digit", hour12: false } : {}),
    }).formatToParts(date);
    const map = {};
    for (const p of parts) {
      map[p.type] = p.value;
    }
    const base = `${map.year}-${map.month}-${map.day}`;
    return includeTime ? `${base} ${map.hour}:${map.minute}` : base;
  } catch {
    return date.toISOString().slice(0, includeTime ? 16 : 10);
  }
}

export function formatDate(value, fallback = "—") {
  if (!value) {
    return fallback;
  }
  const parsed = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return fallback;
  }
  if (activeDateFormat === "iso") {
    return _formatIsoInTz(parsed, false);
  }
  const tz = _resolveTzOption();
  try {
    return new Intl.DateTimeFormat("en-US", {
      month: activeDateFormat === "long" ? "long" : "short",
      day: "numeric",
      year: "numeric",
      timeZone: tz,
    }).format(parsed);
  } catch {
    return parsed.toDateString();
  }
}

export function formatDateTime(value, fallback = "—") {
  if (!value) {
    return fallback;
  }
  const parsed = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return fallback;
  }
  if (activeDateFormat === "iso") {
    return `${_formatIsoInTz(parsed, true)}${activeTimezone === "UTC" ? " UTC" : ""}`;
  }
  const tz = _resolveTzOption();
  try {
    return new Intl.DateTimeFormat("en-US", {
      month: activeDateFormat === "long" ? "long" : "short",
      day: "numeric",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      timeZone: tz,
    }).format(parsed);
  } catch {
    return parsed.toISOString();
  }
}

export function formatShortIsoDate(isoDateStr) {
  if (!isoDateStr) {
    return "";
  }
  const parsed = new Date(`${isoDateStr}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) {
    return isoDateStr;
  }
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  }).format(parsed);
}

export function formatCategoryLabel(category) {
  if (!category) {
    return "Other";
  }
  return category
    .split("_")
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function getDateRangeBounds(dateRange) {
  if (!dateRange || dateRange === "all") {
    return {};
  }
  const daysMap = {
    "7d": 7,
    "30d": 30,
    "90d": 90,
  };
  const days = daysMap[dateRange];
  if (!days) {
    return {};
  }
  const end = new Date();
  const start = new Date(end.getTime() - days * 24 * 60 * 60 * 1000);
  return {
    start_date: start.toISOString(),
    end_date: end.toISOString(),
  };
}

export function getImportanceMeta(importance) {
  switch ((importance || "").toLowerCase()) {
    case "high":
      return { label: "High", variant: "warning" };
    case "medium":
      return { label: "Medium", variant: "primary" };
    default:
      return { label: "Low", variant: "neutral" };
  }
}

export const EVENT_CATEGORY_OPTIONS = [
  { value: "product_launch", label: "Product Launch" },
  { value: "feature_update", label: "Feature Update" },
  { value: "pricing_change", label: "Pricing Change" },
  { value: "partnership", label: "Partnership" },
  { value: "research_development", label: "Research Development" },
  { value: "hiring", label: "Hiring" },
  { value: "business_strategy", label: "Business Strategy" },
  { value: "other", label: "Other" },
];

export const IMPORTANCE_OPTIONS = [
  { value: "high", label: "High" },
  { value: "medium", label: "Medium" },
  { value: "low", label: "Low" },
];

export function getMonitoringStatusMeta(status) {
  switch ((status || "").toLowerCase()) {
    case "ok":
      return { label: "Active", variant: "success" };
    case "error":
    case "robots_blocked":
    case "completed_with_errors":
      return { label: "Attention", variant: "warning" };
    case "inactive":
      return { label: "Archived", variant: "neutral" };
    case "no_sources":
      return { label: "No Sources", variant: "neutral" };
    case "never_run":
      return { label: "Not Run", variant: "neutral" };
    default:
      return { label: status || "Unknown", variant: "neutral" };
  }
}

export function getHindsightStatusMeta(status) {
  switch ((status || "").toLowerCase()) {
    case "retained":
      return { label: "Retained in Memory", variant: "success" };
    case "duplicate":
    case "skipped_duplicate":
      return { label: "Already in Memory", variant: "neutral" };
    case "failed":
      return { label: "Memory Sync Failed", variant: "danger" };
    case "pending":
      return { label: "Memory Pending", variant: "warning" };
    default:
      return { label: status ? formatCategoryLabel(status) : "Not Retained", variant: "neutral" };
  }
}

export function getAnnouncementStatusMeta(processingStatus) {
  switch ((processingStatus || "").toLowerCase()) {
    case "processed":
      return { label: "Extracted", variant: "success" };
    case "failed":
      return { label: "Extraction Failed", variant: "danger" };
    case "skipped_duplicate":
      return { label: "Duplicate Skipped", variant: "neutral" };
    case "skipped_low_signal":
    case "skipped_irrelevant":
      return { label: "Low Signal", variant: "neutral" };
    default:
      return { label: "Pending Extraction", variant: "warning" };
  }
}

export const INSIGHT_CATEGORY_OPTIONS = [
  { value: "market_trends", label: "Market Trends" },
  { value: "competitor_strategy", label: "Competitor Strategy" },
  { value: "product_development_trends", label: "Product Development Trends" },
  { value: "business_opportunities", label: "Business Opportunities" },
  { value: "competitive_risks", label: "Competitive Risks" },
  { value: "emerging_patterns", label: "Emerging Patterns" },
];

export const CONFIDENCE_OPTIONS = [
  { value: "high", label: "High Evidence" },
  { value: "medium", label: "Medium Evidence" },
  { value: "low", label: "Low Evidence" },
];

export function getInsightCategoryMeta(category) {
  switch ((category || "").toLowerCase()) {
    case "market_trends":
      return { label: "Market Trends", variant: "primary" };
    case "competitor_strategy":
      return { label: "Competitor Strategy", variant: "primary" };
    case "product_development_trends":
      return { label: "Product Development Trends", variant: "success" };
    case "business_opportunities":
      return { label: "Business Opportunities", variant: "success" };
    case "competitive_risks":
      return { label: "Competitive Risks", variant: "warning" };
    case "emerging_patterns":
      return { label: "Emerging Patterns", variant: "neutral" };
    default:
      return { label: formatCategoryLabel(category), variant: "neutral" };
  }
}

export function getConfidenceMeta(confidence) {
  switch ((confidence || "").toLowerCase()) {
    case "high":
      return { label: "High Evidence", variant: "success" };
    case "medium":
      return { label: "Medium Evidence", variant: "primary" };
    default:
      return { label: "Low Evidence", variant: "neutral" };
  }
}

export function toDateInputString(date) {
  return date.toISOString().slice(0, 10);
}

export function getHostname(url, fallback = "Original Source") {
  if (!url) {
    return fallback;
  }
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return fallback;
  }
}

export function getSafeExternalUrl(url) {
  if (!url || typeof url !== "string") {
    return null;
  }
  try {
    const parsed = new URL(url.trim());
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

export function extractApiErrorMessage(err, fallback = "Request failed. Please try again.") {
  const data = err?.response?.data;
  if (!data) {
    return err?.message || fallback;
  }
  if (typeof data.detail === "string" && data.detail.trim()) {
    return data.detail;
  }
  if (Array.isArray(data.detail) && data.detail.length > 0) {
    return data.detail
      .map((item) => {
        const field = Array.isArray(item.loc)
          ? item.loc.filter((part) => part !== "body").join(".")
          : "";
        return field ? `${field}: ${item.msg}` : item.msg;
      })
      .filter(Boolean)
      .join(" · ");
  }
  if (typeof data.message === "string" && data.message.trim()) {
    return data.message;
  }
  return fallback;
}
