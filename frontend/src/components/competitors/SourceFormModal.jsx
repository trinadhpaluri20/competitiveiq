import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { Button } from "../ui";

function isValidHttpUrl(value) {
  if (!value || !value.trim()) {
    return false;
  }
  try {
    const parsed = new URL(value.trim());
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

export function SourceFormModal({
  isOpen,
  competitorName = "",
  initialSource = null,
  isSubmitting = false,
  serverError = "",
  onClose,
  onSubmit,
}) {
  const isEditing = Boolean(initialSource);

  const [sourceName, setSourceName] = useState("");
  const [sourceType, setSourceType] = useState("rss");
  const [url, setUrl] = useState("");
  const [maxItems, setMaxItems] = useState(10);
  const [linkSelector, setLinkSelector] = useState("");
  const [articleLinkPattern, setArticleLinkPattern] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [fieldErrors, setFieldErrors] = useState({});

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    setSourceName(initialSource?.source_name || "");
    setSourceType(initialSource?.source_type || "rss");
    setUrl(initialSource?.url || "");
    setMaxItems(initialSource?.max_items ?? 10);
    setLinkSelector(initialSource?.link_selector || "");
    setArticleLinkPattern(initialSource?.article_link_pattern || "");
    setIsActive(initialSource ? Boolean(initialSource.is_active) : true);
    setFieldErrors({});
  }, [isOpen, initialSource]);

  useEffect(() => {
    if (!isOpen) {
      return undefined;
    }
    function handleKeyDown(event) {
      if (event.key === "Escape" && !isSubmitting) {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, isSubmitting, onClose]);

  if (!isOpen) {
    return null;
  }

  function validate() {
    const errors = {};
    if (!sourceName.trim()) {
      errors.source_name = "Source name is required.";
    }
    if (!isValidHttpUrl(url)) {
      errors.url = "Source URL must start with http:// or https://.";
    }
    const maxNum = Number(maxItems);
    if (!Number.isInteger(maxNum) || maxNum < 1 || maxNum > 50) {
      errors.max_items = "Max items must be an integer between 1 and 50.";
    }
    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  }

  async function handleFormSubmit(event) {
    event.preventDefault();
    if (!validate()) {
      return;
    }

    await onSubmit({
      source_name: sourceName.trim(),
      source_type: sourceType,
      url: url.trim(),
      max_items: Number(maxItems),
      link_selector: linkSelector.trim() || null,
      article_link_pattern: articleLinkPattern.trim() || null,
      is_active: isActive,
    });
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#172033]/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="source-modal-title"
    >
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] shadow-lg">
        <div className="flex items-center justify-between border-b border-[#E6EAF0] px-5 py-4">
          <div>
            <h2
              id="source-modal-title"
              className="text-base font-semibold text-[#172033]"
            >
              {isEditing ? "Edit Monitoring Source" : "Add Monitoring Source"}
            </h2>
            {competitorName ? (
              <p className="mt-0.5 text-xs text-[#667085]">
                Configured source for {competitorName}
              </p>
            ) : null}
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            aria-label="Close source dialog"
            className="rounded-lg p-1.5 text-[#667085] hover:bg-[#F5F7FA] hover:text-[#172033] disabled:opacity-50 cursor-pointer"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        <form onSubmit={handleFormSubmit} className="space-y-4 p-5" noValidate>
          {serverError ? (
            <div
              role="alert"
              className="rounded-lg border border-[#B42318]/25 bg-[#B42318]/5 px-3.5 py-2.5 text-xs text-[#B42318]"
            >
              {serverError}
            </div>
          ) : null}

          <div>
            <label
              htmlFor="source-name"
              className="block text-xs font-medium text-[#172033]"
            >
              Source Name <span className="text-[#B42318]">*</span>
            </label>
            <input
              id="source-name"
              name="source_name"
              type="text"
              required
              autoComplete="off"
              value={sourceName}
              onChange={(e) => setSourceName(e.target.value)}
              placeholder="e.g. Official News RSS"
              className="mt-1.5 h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
            />
            {fieldErrors.source_name ? (
              <p className="mt-1 text-xs text-[#B42318]">{fieldErrors.source_name}</p>
            ) : null}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <label
                htmlFor="source-type"
                className="block text-xs font-medium text-[#172033]"
              >
                Source Type
              </label>
              <select
                id="source-type"
                name="source_type"
                value={sourceType}
                onChange={(e) => setSourceType(e.target.value)}
                className="mt-1.5 h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-sm text-[#172033] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
              >
                <option value="rss">RSS / Atom Feed</option>
                <option value="webpage">Public Webpage</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="source-max-items"
                className="block text-xs font-medium text-[#172033]"
              >
                Max Items per Run
              </label>
              <input
                id="source-max-items"
                name="max_items"
                type="number"
                min={1}
                max={50}
                value={maxItems}
                onChange={(e) => setMaxItems(e.target.value)}
                className="mt-1.5 h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-sm text-[#172033] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
              />
              {fieldErrors.max_items ? (
                <p className="mt-1 text-xs text-[#B42318]">{fieldErrors.max_items}</p>
              ) : null}
            </div>
          </div>

          <div>
            <label
              htmlFor="source-url"
              className="block text-xs font-medium text-[#172033]"
            >
              Source URL <span className="text-[#B42318]">*</span>
            </label>
            <input
              id="source-url"
              name="url"
              type="url"
              required
              autoComplete="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://example.com/news"
              className="mt-1.5 h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
            />
            {fieldErrors.url ? (
              <p className="mt-1 text-xs text-[#B42318]">{fieldErrors.url}</p>
            ) : null}
          </div>

          {sourceType === "webpage" ? (
            <div className="grid grid-cols-1 gap-4 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3 sm:grid-cols-2">
              <div>
                <label
                  htmlFor="source-link-selector"
                  className="block text-[11px] font-medium text-[#172033]"
                >
                  CSS Link Selector (optional)
                </label>
                <input
                  id="source-link-selector"
                  name="link_selector"
                  type="text"
                  autoComplete="off"
                  value={linkSelector}
                  onChange={(e) => setLinkSelector(e.target.value)}
                  placeholder="article a[href]"
                  className="mt-1 h-8 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
                />
              </div>
              <div>
                <label
                  htmlFor="source-link-pattern"
                  className="block text-[11px] font-medium text-[#172033]"
                >
                  Link Pattern Regex (optional)
                </label>
                <input
                  id="source-link-pattern"
                  name="article_link_pattern"
                  type="text"
                  autoComplete="off"
                  value={articleLinkPattern}
                  onChange={(e) => setArticleLinkPattern(e.target.value)}
                  placeholder="/news/[a-z0-9-]+"
                  className="mt-1 h-8 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
                />
              </div>
            </div>
          ) : null}

          <label
            htmlFor="source-is-active"
            className="inline-flex items-center gap-2.5 text-xs font-medium text-[#172033] cursor-pointer"
          >
            <input
              id="source-is-active"
              name="is_active"
              type="checkbox"
              checked={isActive}
              onChange={(e) => setIsActive(e.target.checked)}
              className="h-4 w-4 rounded border-[#E6EAF0] text-[#4F46E5] focus:ring-[#4F46E5]"
            />
            Source enabled for public collection
          </label>

          <div className="flex items-center justify-end gap-2.5 border-t border-[#E6EAF0] pt-4">
            <Button
              type="button"
              variant="secondary"
              onClick={onClose}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <Button type="submit" variant="primary" disabled={isSubmitting}>
              {isSubmitting
                ? isEditing
                  ? "Saving..."
                  : "Adding..."
                : isEditing
                ? "Save Source"
                : "Add Source"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
