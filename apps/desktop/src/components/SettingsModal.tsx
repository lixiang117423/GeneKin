import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  PlugZap,
  RefreshCw,
  RotateCcw,
  Save,
  Search,
  Settings,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import type { GeneKinApiClient } from "../api/client";
import { getDict, type UiLang } from "../i18n";
import type {
  AIModelOption,
  AIProviderPreset,
  AISettingsPublicView,
  AITestConnectionResponse,
  ProviderProtocol,
} from "../types/contracts";

interface SettingsModalProps {
  lang: UiLang;
  open: boolean;
  api: GeneKinApiClient;
  presets: AIProviderPreset[];
  settings: AISettingsPublicView | null;
  onClose: () => void;
  onSaved: (updated: AISettingsPublicView) => void;
}

export function SettingsModal({
  lang,
  open,
  api,
  presets,
  settings,
  onClose,
  onSaved,
}: SettingsModalProps) {
  const t = getDict(lang);

  const [selectedId, setSelectedId] = useState<string>("deepseek");
  const [baseUrl, setBaseUrl] = useState<string>("");
  const [model, setModel] = useState<string>("");
  const [protocol, setProtocol] = useState<ProviderProtocol>("openai_compatible");
  const [apiKeyDraft, setApiKeyDraft] = useState<string>("");
  const [clearKeyFlag, setClearKeyFlag] = useState<boolean>(false);
  const [showKey, setShowKey] = useState<boolean>(false);
  const [temperature, setTemperature] = useState<number>(0.2);
  const [privacyPolicy, setPrivacyPolicy] = useState<"strict_summary" | "standard_metadata">(
    "strict_summary"
  );

  const [saving, setSaving] = useState(false);
  const [testing, setTesting] = useState(false);
  const [testResult, setTestResult] = useState<AITestConnectionResponse | null>(null);
  const [saveNotice, setSaveNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [fetchedModels, setFetchedModels] = useState<AIModelOption[]>([]);
  const [modelsSource, setModelsSource] = useState<"live_api" | "catalog_sync" | "preset_fallback">(
    "preset_fallback"
  );
  const [modelsLoading, setModelsLoading] = useState(false);
  const [modelsNote, setModelsNote] = useState<string>("");
  const [modelFilter, setModelFilter] = useState<string>("");
  const fetchSeqRef = useRef<number>(0);

  const presetMap = useMemo(
    () => new Map(presets.map((p) => [p.provider_id, p])),
    [presets]
  );

  const toFallbackItems = useCallback((preset?: AIProviderPreset): AIModelOption[] => {
    return (preset?.recommended_models ?? []).map((id) => ({ id, name: id }));
  }, []);

  const runFetchModels = useCallback(
    async (
      pid: string,
      opts: {
        protocol: ProviderProtocol;
        baseUrl: string;
        apiKeyDraft: string;
        clearKeyFlag: boolean;
        savedModel?: string;
      }
    ) => {
      const seq = ++fetchSeqRef.current;
      const preset = presetMap.get(pid);
      setModelsLoading(true);
      try {
        const res = await api.fetchAIModels({
          provider_name: pid,
          protocol: opts.protocol,
          base_url: opts.baseUrl.trim() || undefined,
          api_key: opts.clearKeyFlag ? "" : opts.apiKeyDraft.trim() || undefined,
        });
        if (seq !== fetchSeqRef.current) return;
        const rawItems: AIModelOption[] =
          res.model_items && res.model_items.length > 0
            ? res.model_items
            : res.models.map((id) => ({ id, name: id }));
        const items = rawItems.length > 0 ? rawItems : toFallbackItems(preset);
        const ids = items.map((m) => m.id);
        setFetchedModels(items);
        setModelsSource(res.source);
        setModelsNote(res.message);
        if (ids.length > 0) {
          const savedM = (opts.savedModel || "").trim();
          setModel((prev) => {
            const trimmed = prev.trim();
            if (!trimmed) return res.default_model || ids[0];
            if (ids.includes(trimmed)) return trimmed;
            // 若当前值并非用户显式保存过的自定义模型，拉到实时/官方目录后立即切至最新默认模型
            if (trimmed !== savedM) {
              return res.default_model || ids[0];
            }
            return prev;
          });
        }
      } catch (err) {
        if (seq !== fetchSeqRef.current) return;
        setFetchedModels(toFallbackItems(preset));
        setModelsSource("preset_fallback");
        setModelsNote(err instanceof Error ? err.message : String(err));
      } finally {
        if (seq === fetchSeqRef.current) {
          setModelsLoading(false);
        }
      }
    },
    [api, presetMap, toFallbackItems]
  );

  const syncFieldsForProvider = (pid: string, currentSettings: AISettingsPublicView | null) => {
    const preset = presetMap.get(pid);
    const saved = currentSettings?.providers?.[pid];
    setBaseUrl(saved?.base_url || preset?.base_url || "");
    setModel(saved?.model || preset?.default_model || "");
    setProtocol(saved?.protocol || preset?.protocol || "openai_compatible");
    setApiKeyDraft("");
    setClearKeyFlag(false);
    setShowKey(false);
    setTestResult(null);
    setErrorMsg(null);
    setModelFilter("");
    setFetchedModels(toFallbackItems(preset));
    setModelsSource("preset_fallback");
    setModelsNote("");
  };

  useEffect(() => {
    if (!open) return;
    const initId = settings?.active_provider || presets[0]?.provider_id || "deepseek";
    setSelectedId(initId);
    setTemperature(settings?.temperature ?? 0.2);
    setPrivacyPolicy(settings?.privacy_policy ?? "strict_summary");
    setSaveNotice(null);
    syncFieldsForProvider(initId, settings);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, settings, presets]);

  // 切换供应商、已有密钥、本地网关或输入/粘贴 API Key 时，防抖自动拉取实时可用模型或 models.dev 官方目录
  useEffect(() => {
    if (!open || !selectedId) return;
    const preset = presetMap.get(selectedId);
    const saved = settings?.providers?.[selectedId];
    const hasSaved = Boolean(saved?.has_api_key && !clearKeyFlag);
    const isLocal = Boolean(
      (preset && !preset.requires_api_key) ||
        baseUrl.includes("127.0.0.1") ||
        baseUrl.includes("localhost")
    );
    const hasTypedKey = apiKeyDraft.trim().length >= 8;
    const delayMs = hasTypedKey ? 550 : hasSaved || isLocal ? 120 : 180;
    const timer = window.setTimeout(() => {
      void runFetchModels(selectedId, {
        protocol,
        baseUrl,
        apiKeyDraft,
        clearKeyFlag,
        savedModel: saved?.model || "",
      });
    }, delayMs);
    return () => window.clearTimeout(timer);
  }, [open, selectedId, protocol, baseUrl, apiKeyDraft, clearKeyFlag, settings, presetMap, runFetchModels]);

  if (!open) return null;

  const activePreset = presetMap.get(selectedId);
  const savedProfile = settings?.providers?.[selectedId];
  const hasSavedKey = Boolean(savedProfile?.has_api_key && !clearKeyFlag);

  const categories: Array<{
    key: AIProviderPreset["category"];
    label: string;
    items: AIProviderPreset[];
  }> = [
    {
      key: "china",
      label: t.settingsCatChina,
      items: presets.filter((p) => p.category === "china"),
    },
    {
      key: "global",
      label: t.settingsCatGlobal,
      items: presets.filter((p) => p.category === "global"),
    },
    {
      key: "local",
      label: t.settingsCatLocal,
      items: presets.filter((p) => p.category === "local"),
    },
    {
      key: "custom",
      label: t.settingsCatCustom,
      items: presets.filter((p) => p.category === "custom"),
    },
  ];

  const handleSelectProvider = (pid: string) => {
    setSelectedId(pid);
    setSaveNotice(null);
    syncFieldsForProvider(pid, settings);
  };

  const handleTest = async () => {
    setTesting(true);
    setTestResult(null);
    setErrorMsg(null);
    try {
      const res = await api.testAISettings({
        provider_name: selectedId,
        protocol,
        base_url: baseUrl.trim(),
        model: model.trim(),
        api_key: apiKeyDraft.trim() || undefined,
      });
      setTestResult(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async () => {
    setSaving(true);
    setErrorMsg(null);
    setSaveNotice(null);
    try {
      const updated = await api.updateAISettings({
        active_provider: selectedId,
        temperature,
        privacy_policy: privacyPolicy,
        providers: {
          [selectedId]: {
            protocol,
            base_url: baseUrl.trim(),
            model: model.trim(),
            api_key: apiKeyDraft.trim() ? apiKeyDraft.trim() : undefined,
            clear_api_key: clearKeyFlag,
          },
        },
      });
      onSaved(updated);
      setApiKeyDraft("");
      setClearKeyFlag(false);
      setSaveNotice(t.settingsSavedToast);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
      onClick={onClose}
    >
      <div
        className="flex max-h-[86vh] w-full max-w-4xl flex-col overflow-hidden rounded-2xl shadow-2xl surface-card"
        style={{ backgroundColor: "var(--bg-surface)" }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* 顶栏 */}
        <div
          className="flex items-start justify-between gap-3 px-5 py-3.5"
          style={{ borderBottom: "1px solid var(--border-hairline)" }}
        >
          <div>
            <h2 className="flex items-center gap-2 text-sm font-semibold">
              <Settings size={15} style={{ color: "var(--accent)" }} />
              {t.settingsModalTitle}
            </h2>
            <p className="mt-0.5 text-[11px]" style={{ color: "var(--text-secondary)" }}>
              {t.settingsModalDesc}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1 hover:opacity-80"
            title={t.closeBtn}
          >
            <X size={16} />
          </button>
        </div>

        {/* 主体左右双栏 */}
        <div className="flex min-h-0 flex-1 flex-col md:flex-row">
          {/* 左侧：15 家 AI 供应商分类清单 */}
          <div
            className="w-full shrink-0 overflow-y-auto p-3 md:w-64"
            style={{
              backgroundColor: "var(--bg-subtle)",
              borderRight: "1px solid var(--border-hairline)",
            }}
          >
            <div className="space-y-3">
              {categories.map(
                (cat) =>
                  cat.items.length > 0 && (
                    <div key={cat.key}>
                      <div
                        className="mb-1 px-1.5 text-[10px] font-semibold uppercase tracking-wide"
                        style={{ color: "var(--text-secondary)" }}
                      >
                        {cat.label}
                      </div>
                      <div className="space-y-1">
                        {cat.items.map((preset) => {
                          const isSelected = preset.provider_id === selectedId;
                          const isActive = settings?.active_provider === preset.provider_id;
                          const hasKey = Boolean(settings?.providers?.[preset.provider_id]?.has_api_key);
                          return (
                            <button
                              key={preset.provider_id}
                              type="button"
                              onClick={() => handleSelectProvider(preset.provider_id)}
                              className="flex w-full items-center justify-between gap-1.5 rounded-lg px-2.5 py-2 text-left text-xs transition"
                              style={{
                                backgroundColor: isSelected
                                  ? "var(--accent-soft)"
                                  : "transparent",
                                color: isSelected ? "var(--accent)" : "var(--text-primary)",
                                fontWeight: isSelected ? 600 : 400,
                              }}
                            >
                              <span className="truncate">
                                {lang === "zh" ? preset.display_name_zh : preset.display_name}
                              </span>
                              <span className="flex shrink-0 items-center gap-1">
                                {hasKey && (
                                  <span
                                    className="inline-block h-2 w-2 rounded-full"
                                    style={{ backgroundColor: "var(--ok)" }}
                                    title={t.settingsSavedBadge}
                                  />
                                )}
                                {isActive && (
                                  <span
                                    className="rounded px-1 py-0.5 text-[9px] font-semibold"
                                    style={{
                                      backgroundColor: "var(--accent)",
                                      color: "#FFFFFF",
                                    }}
                                  >
                                    {t.settingsActiveBadge}
                                  </span>
                                )}
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  )
              )}
            </div>
          </div>

          {/* 右侧：当前选中供应商配置表单 */}
          <div className="flex-1 space-y-4 overflow-y-auto p-5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <div className="text-sm font-semibold">
                  {activePreset
                    ? lang === "zh"
                      ? activePreset.display_name_zh
                      : activePreset.display_name
                    : selectedId}
                </div>
                <div className="mt-0.5 font-mono text-[11px]" style={{ color: "var(--text-secondary)" }}>
                  {selectedId} · protocol: {protocol}
                </div>
              </div>
              {hasSavedKey && savedProfile?.masked_api_key && (
                <span
                  className="inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[11px] font-medium"
                  style={{
                    backgroundColor: "rgba(30, 142, 99, 0.14)",
                    color: "var(--ok)",
                  }}
                >
                  <KeyRound size={11} />
                  {t.settingsSavedBadge}: <code className="font-mono">{savedProfile.masked_api_key}</code>
                </span>
              )}
            </div>

            {/* API Key */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label className="font-medium">{t.settingsApiKeyLabel}</label>
                {hasSavedKey && (
                  <button
                    type="button"
                    onClick={() => {
                      setClearKeyFlag(true);
                      setApiKeyDraft("");
                    }}
                    className="flex items-center gap-1 text-[11px] hover:underline"
                    style={{ color: "var(--danger)" }}
                  >
                    <Trash2 size={11} />
                    {t.settingsClearKeyBtn}
                  </button>
                )}
              </div>
              <div className="flex items-center gap-1.5">
                <input
                  type={showKey ? "text" : "password"}
                  value={apiKeyDraft}
                  onChange={(e) => {
                    setApiKeyDraft(e.target.value);
                    if (clearKeyFlag) setClearKeyFlag(false);
                  }}
                  placeholder={
                    hasSavedKey
                      ? t.settingsKeyKeepHint
                      : lang === "en" && activePreset?.key_placeholder && /[\u4e00-\u9fff]/.test(activePreset.key_placeholder)
                        ? "(Optional for local gateway / Ollama)"
                        : activePreset?.key_placeholder || "sk-..."
                  }
                  className="flex-1 rounded-lg px-3 py-2 font-mono text-xs surface-card"
                />
                <button
                  type="button"
                  onClick={() => setShowKey((v) => !v)}
                  className="rounded-lg p-2 surface-card hover:opacity-80"
                  title={showKey ? "Hide" : "Show"}
                >
                  {showKey ? <EyeOff size={14} /> : <Eye size={14} />}
                </button>
              </div>
            </div>

            {/* Default Model (自动获取 + 下拉选择 + 手动输入) */}
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <label className="font-medium">{t.settingsModelLabel}</label>
                  <span
                    className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                    style={{
                      backgroundColor:
                        modelsSource === "live_api"
                          ? "rgba(30, 142, 99, 0.14)"
                          : modelsSource === "catalog_sync"
                          ? "var(--accent-soft)"
                          : "var(--bg-subtle)",
                      color:
                        modelsSource === "live_api"
                          ? "var(--ok)"
                          : modelsSource === "catalog_sync"
                          ? "var(--accent)"
                          : "var(--text-secondary)",
                    }}
                  >
                    {modelsSource === "live_api"
                      ? `${t.settingsModelsLiveBadge} (${fetchedModels.length})`
                      : modelsSource === "catalog_sync"
                      ? `${t.settingsModelsCatalogBadge} (${fetchedModels.length})`
                      : `${t.settingsModelsPresetBadge} (${fetchedModels.length})`}
                  </span>
                </div>
                <button
                  type="button"
                  disabled={modelsLoading}
                  onClick={() =>
                    void runFetchModels(selectedId, {
                      protocol,
                      baseUrl,
                      apiKeyDraft,
                      clearKeyFlag,
                      savedModel: savedProfile?.model || "",
                    })
                  }
                  className="flex items-center gap-1 rounded-md px-2 py-1 text-[11px] surface-card hover:opacity-85 disabled:opacity-40"
                  style={{ color: "var(--accent)" }}
                >
                  <RefreshCw size={11} className={modelsLoading ? "animate-spin" : ""} />
                  {modelsLoading ? t.settingsFetchingModelsBtn : t.settingsFetchModelsBtn}
                </button>
              </div>

              {fetchedModels.length > 0 && (
                <div className="space-y-1.5">
                  {fetchedModels.length > 10 && (
                    <div className="relative">
                      <Search
                        size={12}
                        className="pointer-events-none absolute left-2.5 top-2.5"
                        style={{ color: "var(--text-secondary)" }}
                      />
                      <input
                        value={modelFilter}
                        onChange={(e) => setModelFilter(e.target.value)}
                        placeholder={t.settingsModelSearchPlaceholder}
                        className="w-full rounded-lg py-1.5 pl-7 pr-2.5 text-xs surface-card"
                      />
                    </div>
                  )}
                  <select
                    aria-label={t.settingsSelectDefaultModel}
                    value={fetchedModels.some((m) => m.id === model) ? model : "__custom__"}
                    onChange={(e) => {
                      if (e.target.value !== "__custom__") {
                        setModel(e.target.value);
                      }
                    }}
                    className="w-full rounded-lg px-2.5 py-2 font-mono text-xs surface-card"
                  >
                    {!fetchedModels.some((m) => m.id === model) && model.trim() && (
                      <option value="__custom__">{model} (custom)</option>
                    )}
                    {fetchedModels
                      .filter((m) => {
                        const q = modelFilter.trim().toLowerCase();
                        return (
                          !q ||
                          m.id.toLowerCase().includes(q) ||
                          m.name.toLowerCase().includes(q)
                        );
                      })
                      .map((m) => (
                        <option key={m.id} value={m.id}>
                          {m.name && m.name.toLowerCase() !== m.id.toLowerCase()
                            ? `${m.name}  [${m.id}]`
                            : m.id}
                        </option>
                      ))}
                  </select>
                </div>
              )}

              <input
                value={model}
                onChange={(e) => setModel(e.target.value)}
                placeholder={
                  activePreset?.default_model || t.settingsCustomModelPlaceholder
                }
                className="w-full rounded-lg px-3 py-2 font-mono text-xs surface-card"
              />

              {modelsNote && (
                <div
                  className="text-[11px]"
                  style={{
                    color:
                      modelsSource === "live_api"
                        ? "var(--ok)"
                        : "var(--text-secondary)",
                  }}
                >
                  {modelsNote}
                </div>
              )}
            </div>

            {/* Base URL */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <label className="font-medium">{t.settingsBaseUrlLabel}</label>
                {activePreset && baseUrl !== activePreset.base_url && (
                  <button
                    type="button"
                    onClick={() => {
                      setBaseUrl(activePreset.base_url);
                      setProtocol(activePreset.protocol);
                    }}
                    className="flex items-center gap-1 text-[11px] hover:underline"
                    style={{ color: "var(--accent)" }}
                  >
                    <RotateCcw size={11} />
                    {t.settingsResetUrlBtn}
                  </button>
                )}
              </div>
              <input
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder={activePreset?.base_url || "https://api.openai.com/v1"}
                className="w-full rounded-lg px-3 py-2 font-mono text-xs surface-card"
              />
            </div>

            {/* Protocol & Temperature */}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label className="block font-medium">{t.settingsProtocolLabel}</label>
                <select
                  value={protocol}
                  onChange={(e) => setProtocol(e.target.value as ProviderProtocol)}
                  className="w-full rounded-lg px-2.5 py-2 text-xs surface-card"
                >
                  <option value="openai_compatible">OpenAI Compatible (/chat/completions)</option>
                  <option value="anthropic">Anthropic Native (/v1/messages)</option>
                  <option value="gemini">Google Gemini Native (:generateContent)</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <label className="flex items-center justify-between font-medium">
                  <span>{t.settingsTempLabel}</span>
                  <span className="font-mono tabular-nums">{temperature.toFixed(1)}</span>
                </label>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.1}
                  value={temperature}
                  onChange={(e) => setTemperature(Number(e.target.value))}
                  className="mt-2 w-full"
                />
              </div>
            </div>

            {/* Privacy Policy */}
            <div
              className="space-y-1.5 rounded-xl p-3"
              style={{ backgroundColor: "var(--bg-subtle)" }}
            >
              <div className="flex items-center gap-1.5 font-medium">
                <ShieldCheck size={13} style={{ color: "var(--accent)" }} />
                {t.settingsPrivacyLabel}
              </div>
              <select
                value={privacyPolicy}
                onChange={(e) =>
                  setPrivacyPolicy(e.target.value as "strict_summary" | "standard_metadata")
                }
                className="w-full rounded-lg px-2.5 py-1.5 text-xs surface-card"
              >
                <option value="strict_summary">{t.settingsPrivacyStrict}</option>
                <option value="standard_metadata">{t.settingsPrivacyMeta}</option>
              </select>
            </div>

            {/* 反馈提示区 */}
            {testResult && (
              <div
                className="rounded-lg p-2.5 text-xs"
                style={{
                  backgroundColor: testResult.ok
                    ? "rgba(30, 142, 99, 0.12)"
                    : "rgba(220, 38, 38, 0.1)",
                  color: testResult.ok ? "var(--ok)" : "var(--danger)",
                }}
              >
                <div className="font-semibold">
                  {testResult.ok ? "✓ " : "✕ "}
                  {testResult.message} ({testResult.latency_ms} ms · {testResult.model})
                </div>
                {testResult.reply_preview && (
                  <div className="mt-0.5 font-mono text-[11px] opacity-85">
                    {testResult.reply_preview}
                  </div>
                )}
              </div>
            )}

            {saveNotice && (
              <div
                className="flex items-center gap-1.5 rounded-lg p-2.5 text-xs font-medium"
                style={{
                  backgroundColor: "rgba(30, 142, 99, 0.12)",
                  color: "var(--ok)",
                }}
              >
                <CheckCircle2 size={14} />
                {saveNotice}
              </div>
            )}

            {errorMsg && (
              <div
                className="rounded-lg p-2.5 text-xs"
                style={{
                  backgroundColor: "rgba(220, 38, 38, 0.1)",
                  color: "var(--danger)",
                }}
              >
                {errorMsg}
              </div>
            )}
          </div>
        </div>

        {/* 底部操作栏 */}
        <div
          className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
          style={{ borderTop: "1px solid var(--border-hairline)" }}
        >
          <button
            type="button"
            disabled={testing || saving}
            onClick={() => void handleTest()}
            className="flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium surface-card hover:opacity-85 disabled:opacity-40"
          >
            <PlugZap size={13} />
            {testing ? t.settingsTestingBtn : t.settingsTestBtn}
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg px-3 py-1.5 text-xs surface-card hover:opacity-85"
            >
              {t.closeBtn}
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSave()}
              className="flex items-center gap-1.5 rounded-lg px-4 py-1.5 text-xs font-medium text-white disabled:opacity-40"
              style={{ backgroundColor: "var(--accent)" }}
            >
              <Save size={13} />
              {saving ? t.settingsSavingBtn : t.settingsSaveBtn}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
