import { useCallback, useEffect, useRef, useState } from "react";
import {
  Brain,
  MessageSquareText,
  PanelRightClose,
  PanelRightOpen,
  Send,
  Sparkles,
  Trash2,
} from "lucide-react";
import { ChatContextSidebar, ChatMessageCard } from "../components/chat";
import { ConfirmActionModal } from "../components/competitors";
import { Badge, Button, Card, CardSkeleton, PageHeader } from "../components/ui";
import { useWorkspace } from "../context/WorkspaceContext";
import { api } from "../services/api";
import { extractApiErrorMessage } from "../utils/formatters";

const SESSION_STORAGE_KEY = "competitoriq_chat_session_v1";

const SUGGESTED_QUESTIONS = [
  "What are the latest developments from OpenAI?",
  "How has Anthropic's product strategy changed?",
  "Compare Google's recent AI developments with OpenAI.",
  "What major changes have happened in competitor pricing?",
  "Which competitors are investing in research and development?",
  "What patterns can you identify from historical competitor activity?",
  "What opportunities should a startup founder consider?",
  "What has changed since the previous month?",
];

function loadSessionMessages() {
  try {
    const raw = sessionStorage.getItem(SESSION_STORAGE_KEY);
    if (!raw) {
      return [];
    }
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function AiChatPage() {
  const { refreshTick } = useWorkspace();

  const [competitors, setCompetitors] = useState([]);
  const [selectedCompIds, setSelectedCompIds] = useState([]);
  const [messages, setMessages] = useState(() => loadSessionMessages());
  const [inputValue, setInputValue] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [selectedMessageId, setSelectedMessageId] = useState(null);
  const [showContextPanel, setShowContextPanel] = useState(true);
  const [clearModalOpen, setClearModalOpen] = useState(false);

  const bottomRef = useRef(null);

  useEffect(() => {
    let active = true;
    api
      .listCompetitors({ include_inactive: false })
      .then((rows) => {
        if (active && Array.isArray(rows)) {
          setCompetitors(rows);
        }
      })
      .catch(() => {
        // Non-blocking fallback
      });
    return () => {
      active = false;
    };
  }, [refreshTick]);

  useEffect(() => {
    try {
      sessionStorage.setItem(SESSION_STORAGE_KEY, JSON.stringify(messages));
    } catch {
      // Ignore quota errors cleanly
    }
  }, [messages]);

  useEffect(() => {
    if (!selectedMessageId) {
      const latestAi = [...messages].reverse().find((m) => m.role === "assistant" && m.data);
      if (latestAi) {
        setSelectedMessageId(latestAi.id);
      }
    }
  }, [messages, selectedMessageId]);

  useEffect(() => {
    if (messages.length > 0 || isSending) {
      bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages.length, isSending]);

  const activeAssistantMsg =
    messages.find((m) => m.id === selectedMessageId && m.data) ||
    [...messages].reverse().find((m) => m.role === "assistant" && m.data) ||
    null;

  function toggleCompetitorScope(id) {
    setSelectedCompIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  }

  const handleSendQuestion = useCallback(
    async (questionOverride = null) => {
      const text = (questionOverride !== null ? questionOverride : inputValue).trim();
      if (text.length < 2 || isSending) {
        return;
      }

      if (questionOverride === null) {
        setInputValue("");
      }

      const historyTurns = messages
        .filter((m) => (m.role === "user" && m.content) || (m.role === "assistant" && m.data?.answer))
        .slice(-6)
        .map((m) => ({
          role: m.role,
          content: m.role === "user" ? m.content : m.data.answer,
        }));

      const userMsg = {
        id: `u-${Date.now()}`,
        role: "user",
        content: text,
        createdAt: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, userMsg]);
      setIsSending(true);

      try {
        const payload = {
          question: text,
          conversation_history: historyTurns,
        };
        if (selectedCompIds.length > 0) {
          payload.competitor_ids = selectedCompIds;
        }
        const data = await api.askChat(payload);
        const aiMsg = {
          id: `a-${Date.now()}`,
          role: "assistant",
          question: text,
          data,
        };
        setMessages((prev) => [...prev, aiMsg]);
        setSelectedMessageId(aiMsg.id);
      } catch (err) {
        const errMsg = {
          id: `e-${Date.now()}`,
          role: "assistant",
          question: text,
          error: extractApiErrorMessage(
            err,
            "Unable to query competitive intelligence chat right now."
          ),
        };
        setMessages((prev) => [...prev, errMsg]);
      } finally {
        setIsSending(false);
      }
    },
    [inputValue, isSending, messages, selectedCompIds]
  );

  function handleKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      handleSendQuestion();
    }
  }

  function handleConfirmClear() {
    setMessages([]);
    setSelectedMessageId(null);
    sessionStorage.removeItem(SESSION_STORAGE_KEY);
    setClearModalOpen(false);
  }

  return (
    <div className="min-w-0 w-full space-y-5">
      <PageHeader
        title="AI Intelligence Chat"
        description="Ask competitive intelligence questions grounded in MySQL events and Hindsight Cloud historical memory."
        badge={
          <Badge variant="primary">
            <Brain className="h-3 w-3" strokeWidth={1.75} />
            competitoriq-intel
          </Badge>
        }
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => setShowContextPanel((prev) => !prev)}
            >
              {showContextPanel ? (
                <>
                  <PanelRightClose className="h-3.5 w-3.5" strokeWidth={1.75} />
                  Hide Context
                </>
              ) : (
                <>
                  <PanelRightOpen className="h-3.5 w-3.5" strokeWidth={1.75} />
                  Show Context
                </>
              )}
            </Button>

            {messages.length > 0 ? (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setClearModalOpen(true)}
                disabled={isSending}
              >
                <Trash2 className="h-3.5 w-3.5" strokeWidth={1.75} />
                Clear Conversation
              </Button>
            ) : null}
          </div>
        }
      />

      {/* Competitor Focus Bar */}
      {competitors.length > 0 ? (
        <Card className="p-3.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-[#667085]">Scope Focus:</span>
            <button
              type="button"
              onClick={() => setSelectedCompIds([])}
              className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer ${
                selectedCompIds.length === 0
                  ? "border-[#4F46E5] bg-[#4F46E5]/10 text-[#4F46E5]"
                  : "border-[#E6EAF0] bg-[#FFFFFF] text-[#667085] hover:text-[#172033]"
              }`}
            >
              Auto / All Competitors
            </button>
            {competitors.map((c) => {
              const active = selectedCompIds.includes(c.id);
              return (
                <button
                  key={c.id}
                  type="button"
                  aria-pressed={active}
                  onClick={() => toggleCompetitorScope(c.id)}
                  className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer ${
                    active
                      ? "border-[#4F46E5] bg-[#4F46E5]/10 text-[#4F46E5]"
                      : "border-[#E6EAF0] bg-[#FFFFFF] text-[#667085] hover:text-[#172033]"
                  }`}
                >
                  {c.name}
                </button>
              );
            })}
          </div>
        </Card>
      ) : null}

      {/* Two-Column Desktop Layout (~70% Main Chat / ~30% Context Panel) */}
      <div
        className={`grid min-w-0 grid-cols-1 gap-6 ${
          showContextPanel ? "lg:grid-cols-12" : ""
        }`}
      >
        {/* Main Conversation Column */}
        <div
          className={`flex min-w-0 flex-col gap-4 ${
            showContextPanel ? "lg:col-span-8" : "lg:col-span-12"
          }`}
        >
          {/* Suggested Questions or Message History */}
          <div
            className={`space-y-4 rounded-xl border border-[#E6EAF0] bg-[#FFFFFF] p-4 md:p-5 ${
              messages.length === 0 && !isSending
                ? "min-h-[340px]"
                : "min-h-[380px] max-h-[68vh] overflow-y-auto"
            }`}
          >
            {messages.length === 0 ? (
              <div className="space-y-4 py-1">
                <div className="text-center">
                  <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-xl border border-[#4F46E5]/20 bg-[#4F46E5]/10 text-[#4F46E5]">
                    <MessageSquareText className="h-5 w-5" strokeWidth={1.75} />
                  </div>
                  <h2 className="mt-3 text-base font-semibold text-[#172033]">
                    Ask Evidence-Grounded Questions
                  </h2>
                  <p className="mx-auto mt-1 max-w-xl text-xs leading-5 text-[#667085]">
                    CompetitorIQ retrieves stored MySQL competitor developments and recalls
                    longitudinal patterns from Hindsight Cloud before generating answers with
                    traceable source links.
                  </p>
                </div>

                <div>
                  <p className="mb-2.5 flex items-center gap-1.5 text-[11px] font-semibold tracking-wide text-[#667085] uppercase">
                    <Sparkles className="h-3.5 w-3.5 text-[#4F46E5]" strokeWidth={1.75} />
                    Suggested Analyst Questions
                  </p>
                  <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                    {SUGGESTED_QUESTIONS.map((q) => (
                      <button
                        key={q}
                        type="button"
                        disabled={isSending}
                        onClick={() => handleSendQuestion(q)}
                        className="rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-3.5 py-2.5 text-left text-xs font-medium text-[#172033] transition-colors hover:border-[#4F46E5]/40 hover:bg-[#FFFFFF] disabled:opacity-50 cursor-pointer"
                      >
                        {q}
                      </button>
                    ))}
                  </div>
                </div>
              </div>
            ) : (
              <>
                {messages.map((msg) => (
                  <ChatMessageCard
                    key={msg.id}
                    message={msg}
                    isSelected={msg.id === activeAssistantMsg?.id}
                    onSelect={() => {
                      if (msg.role === "assistant" && msg.data) {
                        setSelectedMessageId(msg.id);
                      }
                    }}
                    onRetry={(q) => handleSendQuestion(q)}
                  />
                ))}
              </>
            )}

            {isSending ? (
              <div className="space-y-3 rounded-xl border border-[#4F46E5]/20 bg-[#4F46E5]/[0.03] p-4">
                <div className="flex items-center gap-2 text-xs font-semibold text-[#4F46E5]">
                  <Brain className="h-4 w-4 animate-pulse" strokeWidth={1.75} />
                  <span>
                    Retrieving MySQL events &amp; querying Hindsight Cloud (Recall / Reflect)...
                  </span>
                </div>
                <CardSkeleton lines={3} />
              </div>
            ) : null}

            <div ref={bottomRef} />
          </div>

          {/* Input Composer */}
          <Card className="p-3.5">
            <div className="flex flex-col gap-2.5 sm:flex-row sm:items-end">
              <div className="min-w-0 flex-1">
                <label htmlFor="chat-question-input" className="sr-only">
                  Ask a competitive intelligence question
                </label>
                <textarea
                  id="chat-question-input"
                  rows={2}
                  value={inputValue}
                  onChange={(e) => setInputValue(e.target.value)}
                  onKeyDown={handleKeyDown}
                  placeholder="Ask about OpenAI, Anthropic, Google DeepMind, product launches, trends, or pricing gaps... (Enter to send, Shift+Enter for newline)"
                  disabled={isSending}
                  className="w-full resize-none rounded-lg border border-[#E6EAF0] bg-[#F5F7FA] px-3.5 py-2.5 text-sm text-[#172033] placeholder:text-[#667085] focus:border-[#4F46E5] focus:bg-[#FFFFFF] focus:outline-none focus:ring-2 focus:ring-[#4F46E5]/15 disabled:opacity-60"
                />
              </div>

              <Button
                type="button"
                variant="primary"
                size="md"
                onClick={() => handleSendQuestion()}
                disabled={isSending || inputValue.trim().length < 2}
                className="shrink-0"
              >
                <Send className="h-4 w-4" strokeWidth={1.75} />
                {isSending ? "Analyzing..." : "Send"}
              </Button>
            </div>
          </Card>
        </div>

        {/* Right Context Panel (~30%) */}
        {showContextPanel ? (
          <div className="min-w-0 lg:col-span-4">
            <ChatContextSidebar activeResponse={activeAssistantMsg?.data || null} />
          </div>
        ) : null}
      </div>

      <ConfirmActionModal
        isOpen={clearModalOpen}
        title="Clear chat conversation?"
        description="This will remove all questions and responses from your current browser chat session."
        note="Your underlying MySQL events and Hindsight Cloud memories remain completely untouched."
        confirmLabel="Clear Conversation"
        confirmVariant="danger"
        onCancel={() => setClearModalOpen(false)}
        onConfirm={handleConfirmClear}
      />
    </div>
  );
}
