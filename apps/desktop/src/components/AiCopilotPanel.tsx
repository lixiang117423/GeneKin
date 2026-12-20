import { useEffect, useRef, useState, type ReactNode } from "react";
import {
  AlertTriangle,
  MessageSquare,
  RefreshCw,
  Send,
  Settings,
  Sparkles,
  Trash2,
} from "lucide-react";
import { getDict, type UiLang } from "../i18n";
import type {
  AIChatResponse,
  AIInterpretResponse,
  AISettingsPublicView,
} from "../types/contracts";

export interface ChatTurnItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  mode?: AIChatResponse["mode"];
  provider_used?: string;
  model_used?: string;
  citations?: AIChatResponse["citations"];
  warning?: string | null;
}

interface AiCopilotPanelProps {
  lang: UiLang;
  scope: string;
  familyName: string;
  projectReady: boolean;
  aiSettings: AISettingsPublicView | null;
  chatTurns: ChatTurnItem[];
  chatLoading: boolean;
  briefResult: AIInterpretResponse | null;
  briefLoading: boolean;
  onOpenSettings: () => void;
  onAskQuestion: (question: string) => Promise<void>;
  onClearChat: () => void;
  onRefreshBrief: () => Promise<void>;
}

function renderRichInline(text: string): ReactNode[] {
  const tokenRe = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`)/g;
  const parts = text.split(tokenRe);
  return parts.map((part, idx) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
      return (
        <strong key={idx} className="font-semibold">
          {part.slice(2, -2)}
        </strong>
      );
    }
    if (part.startsWith("*") && part.endsWith("*") && part.length > 2) {
      return (
        <em key={idx} className="italic" style={{ fontFamily: '"Times New Roman", serif' }}>
          {part.slice(1, -1)}
        </em>
      );
    }
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
      return (
        <code
          key={idx}
          className="rounded px-1 py-0.5 font-mono text-[11px]"
          style={{ backgroundColor: "var(--bg-subtle)" }}
        >
          {part.slice(1, -1)}
        </code>
      );
    }
    return <span key={idx}>{part}</span>;
  });
}

export function AiCopilotPanel({
  lang,
  scope,
  familyName,
  projectReady,
  aiSettings,
  chatTurns,
  chatLoading,
  briefResult,
  briefLoading,
  onOpenSettings,
  onAskQuestion,
  onClearChat,
  onRefreshBrief,
}: AiCopilotPanelProps) {
  const t = getDict(lang);
  const [tab, setTab] = useState<"chat" | "brief">("chat");
  const [input, setInput] = useState("");
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chatTurns, chatLoading]);

  const starterQuestions =
    lang === "en"
      ? [
          `How many ${familyName || "WRKY"} genes were identified in total?`,
          `Which chromosome has the most ${familyName || "WRKY"} members?`,
          `Which duplication mode dominates ${familyName || "WRKY"} expansion?`,
          `What are the longest protein and median Ka/Ks ratio?`,
        ]
      : [
          `本次分析一共鉴定到多少个${familyName || "WRKY"}？`,
          `哪条染色体上的 ${familyName || "WRKY"} 分布最多？`,
          `${familyName || "WRKY"} 家族以哪种基因复制模式为主？`,
          `最长的蛋白和 Ka/Ks 选择压力中位数是多少？`,
        ];

  const handleSend = async (textOverride?: string) => {
    const q = (textOverride ?? input).trim();
    if (!q || !projectReady || chatLoading) return;
    if (!textOverride) setInput("");
    await onAskQuestion(q);
  };

  return (
    <aside
      className="flex w-92 shrink-0 flex-col overflow-hidden"
      style={{
        backgroundColor: "var(--bg-surface)",
        borderLeft: "1px solid var(--border-hairline)",
      }}
    >
      {/* 头部标题 + 隐私徽章 */}
      <div className="px-3 pt-3 pb-2 space-y-2" style={{ borderBottom: "1px solid var(--border-hairline)" }}>
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1.5 text-xs font-semibold">
            <Sparkles size={14} style={{ color: "var(--accent)" }} />
            {t.aiTitle}
          </div>
          <span
            className="rounded px-1.5 py-0.5 text-[10px]"
            style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent)" }}
          >
            {t.privacyBadge}
          </span>
        </div>

        {/* 紧凑型已保存 AI 供应商状态条（不再每次反复输入 Key） */}
        <div
          className="flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-[11px]"
          style={{ backgroundColor: "var(--bg-subtle)" }}
        >
          <div className="flex min-w-0 items-center gap-1.5">
            <span
              className="inline-block h-2 w-2 shrink-0 rounded-full"
              style={{
                backgroundColor: aiSettings?.configured ? "var(--ok)" : "#94A3B8",
              }}
            />
            <span className="truncate font-medium">
              {aiSettings?.configured
                ? `${aiSettings.active_provider} · ${aiSettings.active_model}`
                : t.aiLocalModeLabel}
            </span>
          </div>
          <button
            type="button"
            onClick={onOpenSettings}
            className="flex shrink-0 items-center gap-1 rounded-md px-2 py-0.5 text-[11px] font-medium surface-card hover:opacity-85"
            style={{ color: "var(--accent)" }}
          >
            <Settings size={11} />
            {t.aiConfigureBtn}
          </button>
        </div>

        {/* 双页签切换：智能问答 vs 模块深度解读 */}
        <div className="flex items-center justify-between gap-1.5">
          <div
            className="grid flex-1 grid-cols-2 rounded-lg p-0.5 text-[11px]"
            style={{ backgroundColor: "var(--bg-subtle)" }}
          >
            <button
              type="button"
              onClick={() => setTab("chat")}
              className="flex items-center justify-center gap-1 rounded-md py-1 font-medium transition"
              style={{
                backgroundColor: tab === "chat" ? "var(--bg-surface)" : "transparent",
                color: tab === "chat" ? "var(--accent)" : "var(--text-secondary)",
                boxShadow: tab === "chat" ? "0 1px 2px rgba(0,0,0,0.06)" : "none",
              }}
            >
              <MessageSquare size={12} />
              {t.aiTabChat}
            </button>
            <button
              type="button"
              onClick={() => setTab("brief")}
              className="flex items-center justify-center gap-1 rounded-md py-1 font-medium transition"
              style={{
                backgroundColor: tab === "brief" ? "var(--bg-surface)" : "transparent",
                color: tab === "brief" ? "var(--accent)" : "var(--text-secondary)",
                boxShadow: tab === "brief" ? "0 1px 2px rgba(0,0,0,0.06)" : "none",
              }}
            >
              <Sparkles size={12} />
              {t.aiTabBrief}
            </button>
          </div>
          {tab === "chat" && chatTurns.length > 0 && (
            <button
              type="button"
              onClick={onClearChat}
              className="rounded-md p-1.5 text-[11px] surface-card hover:opacity-80"
              title={t.aiClearChatBtn}
            >
              <Trash2 size={12} />
            </button>
          )}
        </div>
      </div>

      {/* 内容区 */}
      {tab === "chat" ? (
        <>
          <div className="flex-1 space-y-3 overflow-y-auto p-3 text-xs leading-relaxed">
            {chatTurns.length === 0 ? (
              <div className="space-y-3">
                <div
                  className="rounded-xl p-3"
                  style={{ backgroundColor: "var(--bg-subtle)" }}
                >
                  <div className="font-semibold">{t.aiChatWelcomeTitle}</div>
                  <p
                    className="mt-1 text-[11px] leading-relaxed"
                    style={{ color: "var(--text-secondary)" }}
                  >
                    {t.aiChatWelcomeDesc}
                  </p>
                </div>

                <div className="space-y-1.5">
                  {starterQuestions.map((q) => (
                    <button
                      key={q}
                      type="button"
                      disabled={!projectReady || chatLoading}
                      onClick={() => void handleSend(q)}
                      className="block w-full rounded-lg px-2.5 py-2 text-left text-[11px] transition surface-card hover:opacity-85 disabled:opacity-40"
                    >
                      {q}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              <>
                {chatTurns.map((turn) => (
                  <div
                    key={turn.id}
                    className={turn.role === "user" ? "flex justify-end" : "space-y-1.5"}
                  >
                    {turn.role === "user" ? (
                      <div
                        className="max-w-[88%] rounded-2xl rounded-tr-sm px-3 py-2 text-xs text-white"
                        style={{ backgroundColor: "var(--accent)" }}
                      >
                        {turn.content}
                      </div>
                    ) : (
                      <div className="space-y-2 rounded-xl p-3 surface-card">
                        <div className="flex items-center justify-between text-[10px]">
                          <span
                            className="rounded px-1.5 py-0.5 font-medium"
                            style={{
                              backgroundColor:
                                turn.mode === "live_llm"
                                  ? "rgba(30, 142, 99, 0.14)"
                                  : "var(--accent-soft)",
                              color:
                                turn.mode === "live_llm" ? "var(--ok)" : "var(--accent)",
                            }}
                          >
                            {turn.mode === "live_llm" ? t.aiLiveBadge : t.aiLocalBadge}
                          </span>
                          {turn.model_used && (
                            <span
                              className="truncate font-mono"
                              style={{ color: "var(--text-secondary)" }}
                            >
                              {turn.model_used}
                            </span>
                          )}
                        </div>

                        {turn.warning && (
                          <div
                            className="flex items-start gap-1.5 rounded-md p-2 text-[11px]"
                            style={{
                              backgroundColor: "rgba(230, 159, 0, 0.14)",
                              color: "#92400E",
                            }}
                          >
                            <AlertTriangle size={12} className="mt-0.5 shrink-0" />
                            <span>{turn.warning}</span>
                          </div>
                        )}

                        <div className="space-y-1.5 leading-relaxed">
                          {turn.content.split(/\n{2,}/).map((para, pIdx) => (
                            <p key={pIdx} className="whitespace-pre-wrap">
                              {renderRichInline(para)}
                            </p>
                          ))}
                        </div>

                        {turn.citations && turn.citations.length > 0 && (
                          <div className="flex flex-wrap gap-1 pt-1">
                            {turn.citations.slice(0, 6).map((c) => (
                              <span
                                key={c.ref_id}
                                className="rounded px-1.5 py-0.5 text-[10px] tabular-nums"
                                style={{
                                  backgroundColor: "var(--bg-subtle)",
                                  color: "var(--text-secondary)",
                                }}
                              >
                                {c.label}:{" "}
                                <strong style={{ color: "var(--text-primary)" }}>
                                  {String(c.value)}
                                </strong>
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                ))}
                {chatLoading && (
                  <div
                    className="rounded-xl p-3 text-[11px]"
                    style={{
                      backgroundColor: "var(--bg-subtle)",
                      color: "var(--text-secondary)",
                    }}
                  >
                    {t.aiSendingBtn}
                  </div>
                )}
                <div ref={endRef} />
              </>
            )}
          </div>

          {/* 底部提问输入框 */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleSend();
            }}
            className="flex items-center gap-1.5 p-2.5"
            style={{ borderTop: "1px solid var(--border-hairline)" }}
          >
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder={t.aiChatPlaceholder}
              disabled={!projectReady || chatLoading}
              className="min-w-0 flex-1 rounded-lg px-2.5 py-2 text-xs surface-card disabled:opacity-50"
            />
            <button
              type="submit"
              disabled={!projectReady || chatLoading || !input.trim()}
              className="flex shrink-0 items-center gap-1 rounded-lg px-3 py-2 text-xs font-medium text-white disabled:opacity-40"
              style={{ backgroundColor: "var(--accent)" }}
            >
              <Send size={12} />
              {t.aiSendBtn}
            </button>
          </form>
        </>
      ) : (
        <div className="flex-1 space-y-3 overflow-y-auto p-3 text-xs leading-relaxed">
          <div className="flex items-center justify-between">
            <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
              {t.aiCurrentScopeLabel}:{" "}
              <strong className="font-mono" style={{ color: "var(--text-primary)" }}>
                {scope}
              </strong>
            </span>
            <button
              type="button"
              disabled={!projectReady || briefLoading}
              onClick={() => void onRefreshBrief()}
              className="flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium text-white disabled:opacity-40"
              style={{ backgroundColor: "var(--accent)" }}
            >
              <RefreshCw size={11} className={briefLoading ? "animate-spin" : ""} />
              {briefLoading ? t.interpretingBtn : t.aiRefreshBriefBtn}
            </button>
          </div>

          {briefResult ? (
            <div className="space-y-3">
              <div className="rounded-xl p-3 surface-card">
                <div
                  className="mb-1 flex items-center justify-between text-[11px]"
                  style={{ color: "var(--text-secondary)" }}
                >
                  <span>{t.aiSummaryTitle}</span>
                  <span className="font-mono">{briefResult.mode}</span>
                </div>
                <p>{briefResult.summary}</p>
              </div>

              {briefResult.citations.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {briefResult.citations.map((c) => (
                    <span
                      key={c.ref_id}
                      className="rounded-md px-2 py-1 text-[11px] tabular-nums"
                      style={{ backgroundColor: "var(--accent-soft)", color: "var(--accent)" }}
                    >
                      {c.label}: {String(c.value)}
                    </span>
                  ))}
                </div>
              )}

              <div className="rounded-xl p-3 surface-card">
                <div className="mb-1.5 font-semibold">{t.aiFindingsTitle}</div>
                <ul className="list-disc space-y-1 pl-4">
                  {briefResult.key_findings.map((item, idx) => (
                    <li key={idx}>{item}</li>
                  ))}
                </ul>
              </div>

              {briefResult.candidate_genes.length > 0 && (
                <div className="rounded-xl p-3 surface-card">
                  <div className="mb-1.5 font-semibold">{t.aiCandidatesTitle}</div>
                  <div className="space-y-1.5">
                    {briefResult.candidate_genes.map((g) => (
                      <div
                        key={g.gene_id}
                        className="rounded p-2"
                        style={{ backgroundColor: "var(--bg-subtle)" }}
                      >
                        <div className="font-mono font-semibold">{g.gene_id}</div>
                        <div style={{ color: "var(--text-secondary)" }}>{g.reason}</div>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              <div className="rounded-xl p-3 surface-card">
                <div className="mb-1 font-semibold">{t.aiLimitationsTitle}</div>
                <ul
                  className="list-disc space-y-1 pl-4"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {briefResult.limitations.map((lim, idx) => (
                    <li key={idx}>{lim}</li>
                  ))}
                </ul>
              </div>
            </div>
          ) : (
            <div
              className="rounded-xl p-4 text-xs leading-relaxed"
              style={{ backgroundColor: "var(--bg-subtle)", color: "var(--text-secondary)" }}
            >
              {t.aiEmptyHint}
            </div>
          )}
        </div>
      )}
    </aside>
  );
}
