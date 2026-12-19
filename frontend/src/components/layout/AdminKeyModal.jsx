import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { KeyRound, ShieldAlert, X } from "lucide-react";
import { Button } from "../ui";
import { registerAdminKeyPromptHandler } from "../../services/api";

export function AdminKeyModal() {
  const [pendingRequest, setPendingRequest] = useState(null);
  const [keyInput, setKeyInput] = useState("");
  const [validationError, setValidationError] = useState("");
  const [isVerifying, setIsVerifying] = useState(false);
  const inputRef = useRef(null);
  const promptTokenRef = useRef(0);

  useEffect(() => {
    const unregister = registerAdminKeyPromptHandler(
      ({ errorMessage, submitKey, cancel, resolve }) => {
        promptTokenRef.current += 1;
        setValidationError(errorMessage || "");
        setKeyInput("");
        setIsVerifying(false);
        setPendingRequest({ submitKey, cancel, resolve });
      }
    );
    return unregister;
  }, []);

  useEffect(() => {
    if (!pendingRequest) {
      return undefined;
    }
    function handleKeyDown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        promptTokenRef.current += 1;
        const cancelFn = pendingRequest.cancel;
        const resolveFn = pendingRequest.resolve;
        setPendingRequest(null);
        setKeyInput("");
        setValidationError("");
        setIsVerifying(false);
        if (typeof cancelFn === "function") {
          cancelFn();
        } else if (typeof resolveFn === "function") {
          resolveFn(null);
        }
      }
    }
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [pendingRequest]);

  if (!pendingRequest) {
    return null;
  }

  function handleCancel() {
    promptTokenRef.current += 1;
    const cancelFn = pendingRequest.cancel;
    const resolveFn = pendingRequest.resolve;
    setPendingRequest(null);
    setKeyInput("");
    setValidationError("");
    setIsVerifying(false);
    if (typeof cancelFn === "function") {
      cancelFn();
    } else if (typeof resolveFn === "function") {
      resolveFn(null);
    }
  }

  async function handleSubmit(event) {
    event.preventDefault();
    if (isVerifying) {
      return;
    }
    const cleaned = keyInput.trim();
    if (!cleaned) {
      setValidationError("Enter a valid administrator key to continue.");
      inputRef.current?.focus();
      return;
    }

    if (typeof pendingRequest.submitKey === "function") {
      const token = promptTokenRef.current;
      setIsVerifying(true);
      setValidationError("");
      const result = await pendingRequest.submitKey(cleaned);
      if (promptTokenRef.current !== token) {
        return;
      }
      if (result?.ok) {
        setPendingRequest(null);
        setKeyInput("");
        setValidationError("");
        setIsVerifying(false);
        return;
      }
      if (result?.retryable) {
        setIsVerifying(false);
        setKeyInput("");
        setValidationError(
          result.errorMessage || "Incorrect admin key. Please try again."
        );
        requestAnimationFrame(() => inputRef.current?.focus());
        return;
      }
      setPendingRequest(null);
      setKeyInput("");
      setValidationError("");
      setIsVerifying(false);
      return;
    }

    const resolveFn = pendingRequest.resolve;
    setPendingRequest(null);
    setKeyInput("");
    setValidationError("");
    setIsVerifying(false);
    if (typeof resolveFn === "function") {
      resolveFn(cleaned);
    }
  }

  const dialogContent = (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="admin-key-modal-title"
      className="fixed inset-0 z-[100] flex items-center justify-center bg-[#172033]/40 p-4 backdrop-blur-[1px]"
    >
      <div className="w-full max-w-md rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] shadow-xl">
        <div className="flex items-start justify-between gap-3 border-b border-[#E6EAF0] px-5 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#4F46E5]/10 text-[#4F46E5]">
              <KeyRound className="h-4 w-4" strokeWidth={1.75} />
            </div>
            <div>
              <h2
                id="admin-key-modal-title"
                className="text-sm font-semibold text-[#172033]"
              >
                Administrator Key Required
              </h2>
              <p className="text-xs text-[#667085]">
                Stored in this browser tab session only
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={handleCancel}
            aria-label="Close administrator key dialog"
            className="rounded-lg p-1 text-[#667085] hover:bg-[#F5F7FA] hover:text-[#172033] cursor-pointer"
          >
            <X className="h-4 w-4" strokeWidth={1.75} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 px-5 py-4">
          <p className="text-xs leading-5 text-[#667085]">
            This administrative action requires the backend administrator key. Enter
            your key to continue; it is kept in{" "}
            <code className="rounded bg-[#F5F7FA] px-1 py-0.5 text-[11px] text-[#172033]">
              sessionStorage
            </code>{" "}
            only for this session and sent exclusively on administrative requests.
          </p>

          {validationError ? (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-[#D99525]/30 bg-[#D99525]/10 px-3 py-2 text-xs text-[#945D09]"
            >
              <ShieldAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" strokeWidth={1.75} />
              <span>{validationError}</span>
            </div>
          ) : null}

          <input
            id="ciq-admin-username"
            name="username"
            type="text"
            value="competitoriq-admin"
            readOnly
            autoComplete="username"
            tabIndex={-1}
            aria-hidden="true"
            className="hidden"
          />

          <div>
            <label
              htmlFor="ciq-admin-key-input"
              className="mb-1.5 block text-xs font-medium text-[#172033]"
            >
              X-Admin-Key
            </label>
            <input
              ref={inputRef}
              id="ciq-admin-key-input"
              name="adminKey"
              type="password"
              autoFocus
              autoComplete="current-password"
              readOnly={isVerifying}
              value={keyInput}
              onChange={(e) => {
                setKeyInput(e.target.value);
                if (validationError) setValidationError("");
              }}
              placeholder="Enter backend administrator key"
              className="h-9 w-full rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] px-3 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15"
            />
          </div>

          <div className="flex items-center justify-end gap-2 pt-1">
            <Button type="button" variant="secondary" size="md" onClick={handleCancel}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="md" disabled={isVerifying}>
              {isVerifying ? "Verifying..." : "Continue"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );

  if (typeof document !== "undefined" && document.body) {
    return createPortal(dialogContent, document.body);
  }
  return dialogContent;
}
