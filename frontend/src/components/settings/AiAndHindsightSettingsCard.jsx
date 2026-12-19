import { Brain, Cpu, Info, Lock } from "lucide-react";
import { Badge, Card, CardContent, CardDescription, CardHeader, CardTitle } from "../ui";
import { formatDateTime } from "../../utils/formatters";

export function AiAndHindsightSettingsCard({
  ai,
  hindsight,
  chatReflectEnabled,
  onToggleChatReflect,
}) {
  return (
    <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
      {/* AI Configuration */}
      <Card>
        <CardHeader className="border-b border-[#E6EAF0] pb-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Cpu className="h-4 w-4 text-[#4F46E5]" strokeWidth={1.75} />
              <CardTitle>AI Engine Configuration</CardTitle>
            </div>
            <Badge
              variant={
                ai?.provider_status === "ok"
                  ? "success"
                  : ai?.provider_status === "unconfigured"
                  ? "warning"
                  : "danger"
              }
            >
              {ai?.provider_status === "ok"
                ? "Groq Connected"
                : ai?.provider_status || "Unknown"}
            </Badge>
          </div>
          <CardDescription>
            Validated model parameters and rate-limit protections (API keys are never exposed)
          </CardDescription>
        </CardHeader>

        <CardContent className="space-y-4 p-5 text-xs">
          <dl className="grid grid-cols-2 gap-3 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3.5">
            <div>
              <dt className="text-[11px] text-[#667085]">Active Groq Model</dt>
              <dd className="mt-0.5 font-mono font-semibold text-[#172033]">
                {ai?.groq_model || "—"}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-[#667085]">Groq Credential</dt>
              <dd className="mt-0.5 flex items-center gap-1 font-semibold text-[#172033]">
                <Lock className="h-3 w-3 text-[#16A37A]" strokeWidth={1.75} />
                {ai?.groq_api_key_configured ? "Configured (Redacted)" : "Missing"}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-[#667085]">Rate Limiter Pacing</dt>
              <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">
                {ai?.min_request_interval_seconds ?? 45}s min interval · {ai?.max_retries ?? 3} max retries
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-[#667085]">Completion Token Ceiling</dt>
              <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">
                {ai?.extraction_max_tokens ?? 950} tokens
              </dd>
            </div>
          </dl>

          <p className="text-[11px] leading-4 text-[#667085]">
            <strong className="text-[#172033]">Provider Check:</strong> {ai?.provider_detail || "—"}
          </p>

          <div className="rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] p-3.5">
            <label
              htmlFor="settings-chat-reflect"
              className="flex items-center justify-between gap-3 cursor-pointer"
            >
              <div>
                <span className="block text-xs font-semibold text-[#172033]">
                  Auto-Enable Hindsight Reflect in AI Chat
                </span>
                <span className="mt-0.5 block text-[11px] text-[#667085]">
                  Run longitudinal Reflect synthesis alongside Recall on broad strategy &amp; trend queries
                </span>
              </div>
              <input
                id="settings-chat-reflect"
                name="chatReflectEnabled"
                type="checkbox"
                aria-label="Enable Hindsight Reflect in AI Chat"
                checked={chatReflectEnabled}
                onChange={(e) => onToggleChatReflect(e.target.checked)}
                className="h-4 w-4 accent-[#4F46E5] cursor-pointer"
              />
            </label>
          </div>
        </CardContent>
      </Card>

      {/* Hindsight Persistent Memory */}
      <Card>
        <CardHeader className="border-b border-[#E6EAF0] pb-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Brain className="h-4 w-4 text-[#4F46E5]" strokeWidth={1.75} />
              <CardTitle>Hindsight Cloud Memory</CardTitle>
            </div>
            <Badge
              variant={
                hindsight?.status === "ok"
                  ? "success"
                  : hindsight?.status === "unconfigured"
                  ? "warning"
                  : "danger"
              }
            >
              {hindsight?.connected ? "Connected" : hindsight?.status || "Unavailable"}
            </Badge>
          </div>
          <CardDescription>
            Distinguishes live Hindsight bank inventory from MySQL event retention tracking
          </CardDescription>
        </CardHeader>

        <CardContent className="space-y-4 p-5 text-xs">
          <dl className="grid grid-cols-2 gap-3 rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] p-3.5">
            <div>
              <dt className="text-[11px] text-[#667085]">Persistent Bank ID</dt>
              <dd className="mt-0.5 font-mono font-semibold text-[#172033]">
                {hindsight?.bank_id || "competitoriq-intel"}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-[#667085]">SDK / API Version</dt>
              <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">
                SDK v{hindsight?.sdk_version || "—"} · API {hindsight?.api_version || "—"}
              </dd>
            </div>
            <div className="col-span-2">
              <dt className="text-[11px] text-[#667085]">Cloud Endpoint</dt>
              <dd className="mt-0.5 font-mono text-[11px] text-[#172033]">
                {hindsight?.base_url || "https://api.hindsight.vectorize.io"}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-[#667085]">Bank Documents (Cloud API)</dt>
              <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">
                {hindsight?.bank_documents_count !== null &&
                hindsight?.bank_documents_count !== undefined
                  ? `${hindsight.bank_documents_count}${hindsight.bank_documents_is_estimate ? " (est.)" : ""}`
                  : "Unavailable"}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-[#667085]">Bank Memory Units (Cloud API)</dt>
              <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">
                {hindsight?.bank_memories_count !== null &&
                hindsight?.bank_memories_count !== undefined
                  ? hindsight.bank_memories_count
                  : "Unavailable"}
              </dd>
            </div>
          </dl>

          <dl className="grid grid-cols-2 gap-3 rounded-lg border border-[#E6EAF0] bg-[#FFFFFF] p-3.5 sm:grid-cols-4">
            <div>
              <dt className="text-[11px] text-[#667085]">MySQL Retained</dt>
              <dd className="mt-0.5 font-semibold text-[#16A37A] tabular-nums">
                {hindsight?.mysql_retained_events ?? 0}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-[#667085]">MySQL Deduped</dt>
              <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">
                {hindsight?.mysql_deduplicated_events ?? 0}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-[#667085]">Retention Failed</dt>
              <dd className="mt-0.5 font-semibold text-[#B42318] tabular-nums">
                {hindsight?.mysql_failed_retentions ?? 0}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-[#667085]">Last Retained</dt>
              <dd className="mt-0.5 font-semibold text-[#172033] tabular-nums">
                {formatDateTime(hindsight?.last_retained_at, "Never")}
              </dd>
            </div>
          </dl>

          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#667085]">
            <span className="inline-flex items-center gap-1">
              <Info className="h-3.5 w-3.5" strokeWidth={1.75} />
              Recall: {hindsight?.recall_available ? "Available" : "Unavailable"} · Reflect:{" "}
              {hindsight?.reflect_available ? "Available" : "Unavailable"}
            </span>
            <span className="inline-flex items-center gap-1">
              <Lock className="h-3 w-3 text-[#16A37A]" strokeWidth={1.75} />
              {hindsight?.hindsight_api_key_configured ? "Key Configured" : "Key Missing"}
            </span>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
