import { useEffect } from "react";
import { AlertTriangle, X } from "lucide-react";
import { Button } from "../ui";

export function ConfirmActionModal({
  isOpen,
  title,
  description,
  note,
  confirmLabel = "Confirm",
  confirmVariant = "danger",
  isSubmitting = false,
  error = "",
  onCancel,
  onConfirm,
}) {
  useEffect(() => {
    if (!isOpen) {
      return undefined;
    }
    function handleKeyDown(event) {
      if (event.key === "Escape" && !isSubmitting) {
        onCancel();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, isSubmitting, onCancel]);

  if (!isOpen) {
    return null;
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#172033]/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="confirm-action-title"
    >
      <div className="w-full max-w-md rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] shadow-lg">
        <div className="flex items-start justify-between gap-3 border-b border-[#E6EAF0] px-5 py-4">
          <div className="flex items-start gap-3">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[#D99525]/25 bg-[#D99525]/10 text-[#D99525]">
              <AlertTriangle className="h-4 w-4" strokeWidth={1.75} />
            </div>
            <div>
              <h2
                id="confirm-action-title"
                className="text-sm font-semibold text-[#172033]"
              >
                {title}
              </h2>
              <p className="mt-1 text-xs leading-5 text-[#667085]">{description}</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onCancel}
            disabled={isSubmitting}
            aria-label="Close confirmation dialog"
            className="rounded-lg p-1 text-[#667085] hover:bg-[#F5F7FA] hover:text-[#172033] disabled:opacity-50 cursor-pointer"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        <div className="space-y-3 px-5 py-4">
          {note ? (
            <div className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-3 py-2.5 text-xs leading-5 text-[#667085]">
              {note}
            </div>
          ) : null}

          {error ? (
            <div
              role="alert"
              className="rounded-lg border border-[#B42318]/25 bg-[#B42318]/5 px-3 py-2 text-xs text-[#B42318]"
            >
              {error}
            </div>
          ) : null}

          <div className="flex items-center justify-end gap-2.5 pt-1">
            <Button
              type="button"
              variant="secondary"
              onClick={onCancel}
              disabled={isSubmitting}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant={confirmVariant}
              onClick={onConfirm}
              disabled={isSubmitting}
            >
              {isSubmitting ? "Processing..." : confirmLabel}
            </Button>
          </div>
        </div>
      </div>
    </div>
  );
}
