import { useEffect, useState } from "react";
import { Plus, Trash2, X } from "lucide-react";
import { Button } from "../ui";

function isValidHttpUrl(value) {
  if (!value || !value.trim()) {
    return true;
  }
  try {
    const parsed = new URL(value.trim());
    return parsed.protocol === "http:" || parsed.protocol === "https:";
  } catch {
    return false;
  }
}

let nextInitialSourceRowId = 1;

function makeEmptyInitialSource() {
  const rowId = `row-${nextInitialSourceRowId}`;
  nextInitialSourceRowId += 1;
  return {
    _rowId: rowId,
    source_name: "",
    source_type: "rss",
    url: "",
    max_items: 10,
  };
}

export function CompetitorFormModal({
  isOpen,
  initialCompetitor = null,
  isSubmitting = false,
  serverError = "",
  onClose,
  onSubmit,
}) {
  const isEditing = Boolean(initialCompetitor);

  const [name, setName] = useState("");
  const [websiteUrl, setWebsiteUrl] = useState("");
  const [industry, setIndustry] = useState("");
  const [logoUrl, setLogoUrl] = useState("");
  const [description, setDescription] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [initialSources, setInitialSources] = useState([]);
  const [fieldErrors, setFieldErrors] = useState({});

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    setName(initialCompetitor?.name || "");
    setWebsiteUrl(initialCompetitor?.website_url || "");
    setIndustry(initialCompetitor?.industry || "");
    setLogoUrl(initialCompetitor?.logo_url || "");
    setDescription(initialCompetitor?.description || "");
    setIsActive(initialCompetitor ? Boolean(initialCompetitor.is_active) : true);
    setInitialSources([]);
    setFieldErrors({});
  }, [isOpen, initialCompetitor]);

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

  function handleAddSourceRow() {
    setInitialSources((prev) => [...prev, makeEmptyInitialSource()]);
  }

  function handleRemoveSourceRow(idx) {
    setInitialSources((prev) => prev.filter((_, i) => i !== idx));
  }

  function handleSourceChange(idx, key, value) {
    setInitialSources((prev) =>
      prev.map((row, i) => (i === idx ? { ...row, [key]: value } : row))
    );
  }

  function validate() {
    const errors = {};
    if (!name.trim()) {
      errors.name = "Company name is required.";
    } else if (name.trim().length > 255) {
      errors.name = "Company name must be 255 characters or fewer.";
    }

    if (websiteUrl.trim() && !isValidHttpUrl(websiteUrl)) {
      errors.website_url = "Website URL must start with http:// or https://.";
    }

    if (logoUrl.trim() && !isValidHttpUrl(logoUrl)) {
      errors.logo_url = "Logo URL must start with http:// or https://.";
    }

    if (!isEditing && initialSources.length > 0) {
      const sourceErrors = {};
      initialSources.forEach((src, idx) => {
        const rowErr = {};
        if (!src.source_name.trim()) {
          rowErr.source_name = "Source name is required.";
        }
        if (!src.url.trim() || !isValidHttpUrl(src.url)) {
          rowErr.url = "Enter a valid http:// or https:// URL.";
        }
        const maxItemsNum = Number(src.max_items);
        if (!Number.isInteger(maxItemsNum) || maxItemsNum < 1 || maxItemsNum > 50) {
          rowErr.max_items = "Max items must be between 1 and 50.";
        }
        if (Object.keys(rowErr).length > 0) {
          sourceErrors[idx] = rowErr;
        }
      });
      if (Object.keys(sourceErrors).length > 0) {
        errors.sources = sourceErrors;
      }
    }

    setFieldErrors(errors);
    return Object.keys(errors).length === 0;
  }

  async function handleFormSubmit(event) {
    event.preventDefault();
    if (!validate()) {
      return;
    }

    const payload = {
      name: name.trim(),
      website_url: websiteUrl.trim() || null,
      industry: industry.trim() || null,
      logo_url: logoUrl.trim() || null,
      description: description.trim() || null,
      is_active: isActive,
    };

    if (!isEditing && initialSources.length > 0) {
      payload.sources = initialSources.map((src) => ({
        source_name: src.source_name.trim(),
        source_type: src.source_type,
        url: src.url.trim(),
        max_items: Number(src.max_items) || 10,
        is_active: true,
      }));
    }

    await onSubmit(payload);
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#172033]/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="competitor-modal-title"
    >
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] shadow-lg">
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-[#E6EAF0] bg-[#FFFFFF] px-5 py-4">
          <div>
            <h2
              id="competitor-modal-title"
              className="text-base font-semibold text-[#172033]"
            >
              {isEditing ? `Edit ${initialCompetitor.name}` : "Add Competitor"}
            </h2>
            <p className="mt-0.5 text-xs text-[#667085]">
              {isEditing
                ? "Update competitor metadata and active monitoring status."
                : "Register an organization to monitor and optionally attach initial public sources."}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            aria-label="Close modal"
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

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label
                htmlFor="competitor-name"
                className="block text-xs font-medium text-[#172033]"
              >
                Company Name <span className="text-[#B42318]">*</span>
              </label>
              <input
                id="competitor-name"
                name="name"
                type="text"
                required
                autoComplete="organization"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Mistral AI"
                className="mt-1.5 h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
              />
              {fieldErrors.name ? (
                <p className="mt-1 text-xs text-[#B42318]">{fieldErrors.name}</p>
              ) : null}
            </div>

            <div>
              <label
                htmlFor="competitor-website"
                className="block text-xs font-medium text-[#172033]"
              >
                Website
              </label>
              <input
                id="competitor-website"
                name="website_url"
                type="url"
                autoComplete="url"
                value={websiteUrl}
                onChange={(e) => setWebsiteUrl(e.target.value)}
                placeholder="https://example.com"
                className="mt-1.5 h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
              />
              {fieldErrors.website_url ? (
                <p className="mt-1 text-xs text-[#B42318]">{fieldErrors.website_url}</p>
              ) : null}
            </div>

            <div>
              <label
                htmlFor="competitor-industry"
                className="block text-xs font-medium text-[#172033]"
              >
                Industry
              </label>
              <input
                id="competitor-industry"
                name="industry"
                type="text"
                autoComplete="off"
                value={industry}
                onChange={(e) => setIndustry(e.target.value)}
                placeholder="e.g. Artificial Intelligence"
                className="mt-1.5 h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
              />
            </div>

            <div className="sm:col-span-2">
              <label
                htmlFor="competitor-logo-url"
                className="block text-xs font-medium text-[#172033]"
              >
                Company Logo URL <span className="text-[#667085]">(optional)</span>
              </label>
              <input
                id="competitor-logo-url"
                name="logo_url"
                type="url"
                autoComplete="url"
                value={logoUrl}
                onChange={(e) => setLogoUrl(e.target.value)}
                placeholder="https://example.com/logo.png"
                className="mt-1.5 h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
              />
              {fieldErrors.logo_url ? (
                <p className="mt-1 text-xs text-[#B42318]">{fieldErrors.logo_url}</p>
              ) : null}
            </div>

            <div className="sm:col-span-2">
              <label
                htmlFor="competitor-description"
                className="block text-xs font-medium text-[#172033]"
              >
                Description
              </label>
              <textarea
                id="competitor-description"
                name="description"
                rows={3}
                autoComplete="off"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Brief summary of core products, models, and competitive focus."
                className="mt-1.5 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 py-2 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
              />
            </div>

            <div className="sm:col-span-2">
              <label
                htmlFor="competitor-is-active"
                className="inline-flex items-center gap-2.5 text-xs font-medium text-[#172033] cursor-pointer"
              >
                <input
                  id="competitor-is-active"
                  name="is_active"
                  type="checkbox"
                  checked={isActive}
                  onChange={(e) => setIsActive(e.target.checked)}
                  className="h-4 w-4 rounded border-[#E6EAF0] text-[#4F46E5] focus:ring-[#4F46E5]"
                />
                Active monitoring enabled
              </label>
            </div>
          </div>

          {!isEditing ? (
            <div className="border-t border-[#E6EAF0] pt-4">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h3 className="text-xs font-semibold text-[#172033]">
                    Initial Public Sources (Optional)
                  </h3>
                  <p className="text-[11px] text-[#667085]">
                    You can also add or configure sources later on the competitor detail page.
                  </p>
                </div>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  onClick={handleAddSourceRow}
                >
                  <Plus className="h-3.5 w-3.5" strokeWidth={1.75} />
                  Add Source
                </Button>
              </div>

              {initialSources.length > 0 ? (
                <div className="mt-3 space-y-3">
                  {initialSources.map((src, idx) => {
                    const rowErr = fieldErrors.sources?.[idx] || {};
                    const rowUid = src._rowId || `row-${idx}`;
                    const nameInputId = `competitor-initial-source-${rowUid}-name`;
                    const typeSelectId = `competitor-initial-source-${rowUid}-type`;
                    const maxItemsInputId = `competitor-initial-source-${rowUid}-max-items`;
                    const urlInputId = `competitor-initial-source-${rowUid}-url`;
                    return (
                      <div
                        key={rowUid}
                        className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3"
                      >
                        <div className="flex items-center justify-between gap-2 pb-2">
                          <span className="text-xs font-medium text-[#172033]">
                            Source #{idx + 1}
                          </span>
                          <button
                            type="button"
                            onClick={() => handleRemoveSourceRow(idx)}
                            className="inline-flex items-center gap-1 text-xs text-[#B42318] hover:underline cursor-pointer"
                          >
                            <Trash2 className="h-3 w-3" strokeWidth={1.75} />
                            Remove
                          </button>
                        </div>

                        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
                          <div>
                            <label
                              htmlFor={nameInputId}
                              className="block text-[11px] font-medium text-[#667085]"
                            >
                              Source Name
                            </label>
                            <input
                              id={nameInputId}
                              name={`initial_source_${rowUid}_name`}
                              type="text"
                              autoComplete="off"
                              value={src.source_name}
                              onChange={(e) =>
                                handleSourceChange(idx, "source_name", e.target.value)
                              }
                              placeholder="Official Blog RSS"
                              className="mt-1 h-8 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
                            />
                            {rowErr.source_name ? (
                              <p className="mt-1 text-[11px] text-[#B42318]">
                                {rowErr.source_name}
                              </p>
                            ) : null}
                          </div>

                          <div>
                            <label
                              htmlFor={typeSelectId}
                              className="block text-[11px] font-medium text-[#667085]"
                            >
                              Type
                            </label>
                            <select
                              id={typeSelectId}
                              name={`initial_source_${rowUid}_type`}
                              value={src.source_type}
                              onChange={(e) =>
                                handleSourceChange(idx, "source_type", e.target.value)
                              }
                              className="mt-1 h-8 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
                            >
                              <option value="rss">RSS / Atom Feed</option>
                              <option value="webpage">Public Webpage</option>
                            </select>
                          </div>

                          <div>
                            <label
                              htmlFor={maxItemsInputId}
                              className="block text-[11px] font-medium text-[#667085]"
                            >
                              Max Items
                            </label>
                            <input
                              id={maxItemsInputId}
                              name={`initial_source_${rowUid}_max_items`}
                              type="number"
                              min={1}
                              max={50}
                              autoComplete="off"
                              value={src.max_items}
                              onChange={(e) =>
                                handleSourceChange(idx, "max_items", e.target.value)
                              }
                              className="mt-1 h-8 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
                            />
                            {rowErr.max_items ? (
                              <p className="mt-1 text-[11px] text-[#B42318]">
                                {rowErr.max_items}
                              </p>
                            ) : null}
                          </div>

                          <div className="sm:col-span-3">
                            <label
                              htmlFor={urlInputId}
                              className="block text-[11px] font-medium text-[#667085]"
                            >
                              Source URL
                            </label>
                            <input
                              id={urlInputId}
                              name={`initial_source_${rowUid}_url`}
                              type="url"
                              autoComplete="url"
                              value={src.url}
                              onChange={(e) =>
                                handleSourceChange(idx, "url", e.target.value)
                              }
                              placeholder="https://example.com/news/rss.xml"
                              className="mt-1 h-8 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-2.5 text-xs text-[#172033] focus:border-[#4F46E5] focus:outline-none"
                            />
                            {rowErr.url ? (
                              <p className="mt-1 text-[11px] text-[#B42318]">
                                {rowErr.url}
                              </p>
                            ) : null}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              ) : null}
            </div>
          ) : null}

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
                  : "Creating..."
                : isEditing
                ? "Save Changes"
                : "Create Competitor"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}
