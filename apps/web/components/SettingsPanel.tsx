"use client";

import {
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  RotateCcw,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { getLlmProviderTemplates, testLlmConfig } from "../lib/api";
import { useI18n } from "../lib/i18n";
import type { LLMConfig, LLMProviderId, LLMProviderTemplate } from "../lib/types";
import { PurperMark } from "./PurperLogo";

const STORAGE_KEY = "qaagent.llmConfig.v1";
const REMEMBER_KEY_DEFAULT = process.env.NEXT_PUBLIC_PERSIST_LLM_KEYS === "true";
const CUSTOM_MODEL_SENTINEL = "__custom_model__";

type Props = {
  open: boolean;
  activeConfig: LLMConfig | null;
  onClose: () => void;
  onConfigChange: (config: LLMConfig | null) => void;
  onNotice: (message: string) => void;
};

export function SettingsPanel({ open, activeConfig, onClose, onConfigChange, onNotice }: Props) {
  const { t } = useI18n();
  const [templates, setTemplates] = useState<LLMProviderTemplate[]>([]);
  const [config, setConfig] = useState<LLMConfig | null>(null);
  const [rememberKey, setRememberKey] = useState(REMEMBER_KEY_DEFAULT);
  const [storageError, setStorageError] = useState(false);
  const [customModelMode, setCustomModelMode] = useState(false);
  const [showApiKey, setShowApiKey] = useState(false);
  const [testing, setTesting] = useState(false);
  const testRequest = useRef(0);
  const [testResult, setTestResult] = useState<{ ok: boolean; message: string } | null>(null);

  useEffect(() => {
    let cancelled = false;
    getLlmProviderTemplates()
      .then((items) => {
        if (cancelled) return;
        setTemplates(items);
        if (!items[0]) return;
        try {
          const saved = loadSavedConfig();
          const matched = items.find((item) => item.id === saved?.config.provider);
          if (saved && matched) {
            setRememberKey(saved.rememberKey);
            setCustomModelMode(!matched.models.some((model) => model.id === saved.config.model));
            setConfig(saved.config);
            onConfigChange(isUsable(saved.config, items) ? saved.config : null);
            return;
          }
        } catch {
          setStorageError(true);
        }
        setConfig(configFromTemplate(items[0]));
        onConfigChange(null);
      })
      .catch((error) => {
        if (!cancelled) onNotice(error instanceof Error ? error.message : "Failed to load LLM providers.");
      });
    return () => { cancelled = true; };
  }, [onConfigChange, onNotice]);

  const invalidateTest = useCallback(() => {
    testRequest.current++;
    setTesting(false);
    setTestResult(null);
  }, []);

  const closePanel = useCallback(() => {
    setShowApiKey(false);
    invalidateTest();
    onClose();
  }, [invalidateTest, onClose]);

  useEffect(() => {
    if (!open) return;
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") closePanel();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, closePanel]);

  const template = useMemo(
    () => templates.find((item) => item.id === config?.provider) || templates[0],
    [templates, config?.provider]
  );
  const usable = activeConfig !== null;

  const isPresetModel = Boolean(
    template && config && template.models.some((item) => item.id === config.model)
  );
  const showCustomInput = customModelMode || !isPresetModel;

  function persistConfig(next: LLMConfig | null, remember: boolean) {
    setRememberKey(remember);
    try {
      if (next) {
        localStorage.setItem(STORAGE_KEY, JSON.stringify({
          ...next, api_key: remember ? next.api_key : "", rememberKey: remember,
        }));
      } else {
        localStorage.removeItem(STORAGE_KEY);
      }
      setStorageError(false);
    } catch {
      setStorageError(true);
    }
  }

  function updateConfig(next: LLMConfig, remember = rememberKey) {
    setConfig(next);
    invalidateTest();
    persistConfig(next, remember);
    onConfigChange(isUsable(next, templates) ? next : null);
  }

  function handleProviderChange(provider: LLMProviderId) {
    const nextTemplate = templates.find((item) => item.id === provider);
    if (!nextTemplate) return;
    setShowApiKey(false);
    setCustomModelMode(false);
    updateConfig(configFromTemplate(nextTemplate), REMEMBER_KEY_DEFAULT);
  }

  function handlePresetSelect(value: string) {
    if (!config) return;
    if (value === CUSTOM_MODEL_SENTINEL) {
      setCustomModelMode(true);
      return;
    }
    setCustomModelMode(false);
    updateConfig({ ...config, model: value });
  }

  function handleResetFallback() {
    if (!templates[0]) return;
    setShowApiKey(false);
    setCustomModelMode(false);
    invalidateTest();
    const reset = configFromTemplate(templates[0]);
    setConfig(reset);
    persistConfig(null, REMEMBER_KEY_DEFAULT);
    onConfigChange(null);
    onNotice(t.resetConfigNotice);
  }

  async function handleTest() {
    if (!activeConfig) return;
    const request = ++testRequest.current;
    setTesting(true);
    setTestResult(null);
    try {
      const result = await testLlmConfig(activeConfig);
      if (request !== testRequest.current) return;
      const formatted = result.ok
        ? `${t.testSuccessPrefix}${result.message}`
        : `${t.testFailPrefix}${result.message}`;
      setTestResult({ ok: result.ok, message: formatted });
      onNotice(formatted);
    } catch (error) {
      if (request !== testRequest.current) return;
      const detail = error instanceof Error ? error.message : "LLM test failed.";
      const formatted = `${t.testFailPrefix}${detail}`;
      setTestResult({ ok: false, message: formatted });
      onNotice(formatted);
    } finally {
      if (request === testRequest.current) setTesting(false);
    }
  }

  if (!open) return null;

  return (
    <div
      className="settings-overlay"
      onClick={(event) => {
        if (event.target === event.currentTarget) closePanel();
      }}
    >
      <section className="settings-panel" role="dialog" aria-modal="true" aria-label={t.settingsTitle}>
        <div className="settings-header">
          <div>
            <div className="brand">
              <div className="brand-mark">
                <PurperMark size={28} />
              </div>
              <span>{t.settingsTitle}</span>
            </div>
            <div className="settings-subtitle">{t.settingsSubtitle}</div>
          </div>
          <button
            type="button"
            className="icon-button secondary-button"
            title="Close settings"
            aria-label="Close settings"
            onClick={closePanel}
          >
            <X size={17} />
          </button>
        </div>

        {config && template ? (
          <div className="settings-body">
            <label className="field-label">
              {t.providerLabel}
              <select
                className="select"
                value={config.provider}
                onChange={(event) => handleProviderChange(event.target.value as LLMProviderId)}
              >
                {templates.map((item) => (
                  <option value={item.id} key={item.id}>
                    {item.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="field-label">
              {t.presetModelLabel}
              <select
                className="select"
                value={showCustomInput ? CUSTOM_MODEL_SENTINEL : config.model}
                onChange={(event) => handlePresetSelect(event.target.value)}
              >
                {template.models.map((model) => (
                  <option value={model.id} key={model.id}>
                    {model.label}
                  </option>
                ))}
                <option value={CUSTOM_MODEL_SENTINEL}>{t.customModelOption}</option>
              </select>
            </label>

            {showCustomInput ? (
              <label className="field-label">
                {t.customModelInputLabel}
                <input
                  className="field"
                  value={config.model}
                  placeholder={template.default_model}
                  onChange={(event) => updateConfig({ ...config, model: event.target.value })}
                />
              </label>
            ) : null}

            <label className="field-label">
              {t.baseUrlLabel}
              <input
                className="field"
                value={config.base_url || ""}
                onChange={(event) => updateConfig({ ...config, base_url: event.target.value })}
                disabled={!template.supports_custom_base_url && config.provider !== "azure_openai"}
              />
            </label>

            {config.provider === "azure_openai" ? (
              <label className="field-label">
                {t.apiVersionLabel}
                <input
                  className="field"
                  value={config.api_version || ""}
                  onChange={(event) => updateConfig({ ...config, api_version: event.target.value })}
                />
              </label>
            ) : null}

            <label className="field-label">
              {template.api_key_label}
              <div className="input-with-action">
                <input
                  className="field"
                  type={showApiKey ? "text" : "password"}
                  value={config.api_key || ""}
                  onChange={(event) => updateConfig({ ...config, api_key: event.target.value })}
                  placeholder={
                    template.api_key_required
                      ? t.apiKeyRequiredPlaceholder
                      : t.apiKeyOptionalPlaceholder
                  }
                />
                <button
                  type="button"
                  className="input-action-btn"
                  title={showApiKey ? t.hideApiKey : t.showApiKey}
                  aria-label={showApiKey ? t.hideApiKey : t.showApiKey}
                  onClick={() => setShowApiKey((prev) => !prev)}
                >
                  {showApiKey ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              </div>
            </label>

            <div className="privacy-banner">
              <label className="check-row">
                <input
                  type="checkbox"
                  checked={rememberKey}
                  onChange={(event) => persistConfig(config, event.target.checked)}
                />
                {t.rememberApiKey}
              </label>
              <span>{rememberKey ? t.privacyNotePersisted : t.privacyNote}</span>
              {storageError && <strong role="alert">{t.storageError}</strong>}
            </div>

            <div className="control-grid">
              <label className="field-label">
                {t.temperatureLabel}
                <input
                  className="field"
                  type="number"
                  min="0"
                  max="2"
                  step="0.1"
                  value={config.options.temperature}
                  onChange={(event) =>
                    updateConfig({
                      ...config,
                      options: { ...config.options, temperature: Number(event.target.value) },
                    })
                  }
                />
              </label>
              <label className="field-label">
                {t.maxTokensLabel}
                <input
                  className="field"
                  type="number"
                  min="128"
                  max="8000"
                  step="128"
                  value={config.options.max_tokens}
                  onChange={(event) =>
                    updateConfig({
                      ...config,
                      options: { ...config.options, max_tokens: Number(event.target.value) },
                    })
                  }
                />
              </label>
            </div>

            <div className={`settings-state ${usable ? "ok" : "idle"}`}>
              {usable ? <CheckCircle2 size={16} /> : <KeyRound size={16} />}
              <span>
                {usable ? `${t.stateActivePrefix}${template.label} / ${config.model}` : t.stateFallback}
              </span>
            </div>

            {testResult ? (
              <div className={`test-result-banner ${testResult.ok ? "ok" : "fail"}`}>
                {testResult.ok ? (
                  <CheckCircle2 size={16} style={{ flex: "0 0 auto", marginTop: 1 }} />
                ) : (
                  <AlertCircle size={16} style={{ flex: "0 0 auto", marginTop: 1 }} />
                )}
                <span>{testResult.message}</span>
              </div>
            ) : null}

            <div className="settings-actions">
              <button
                type="button"
                className="primary-button"
                onClick={() => void handleTest()}
                disabled={!usable || testing}
              >
                {testing ? (
                  <Loader2 size={15} className="spin" />
                ) : (
                  <CheckCircle2 size={15} />
                )}
                {testing ? t.testingButton : t.testButton}
              </button>

              {usable || rememberKey || storageError ? (
                <button
                  type="button"
                  className="secondary-button"
                  onClick={handleResetFallback}
                >
                  <RotateCcw size={14} />
                  {t.resetConfigButton}
                </button>
              ) : null}
            </div>
          </div>
        ) : (
          <div className="settings-body">
            <div className="settings-state idle">
              <Loader2 size={16} className="spin" /> Loading providers...
            </div>
          </div>
        )}
      </section>
    </div>
  );
}

function configFromTemplate(template: LLMProviderTemplate, apiKey = ""): LLMConfig {
  return {
    provider: template.id,
    model: template.default_model,
    api_key: template.api_key_required ? apiKey : "",
    base_url: template.base_url || "",
    api_version: template.id === "azure_openai" ? "2024-02-15-preview" : "",
    options: {
      temperature: 0.1,
      max_tokens: 900,
    },
  };
}

function isUsable(config: LLMConfig, templates: LLMProviderTemplate[]) {
  const template = templates.find((item) => item.id === config.provider);
  if (!template) return false;
  if (!config.model) return false;
  if (template.api_key_required && !config.api_key) return false;
  if ((template.supports_custom_base_url || config.provider === "azure_openai") && !config.base_url) {
    return false;
  }
  return true;
}

function loadSavedConfig() {
  const raw = localStorage.getItem(STORAGE_KEY);
  if (!raw) return null;
  // Older entries used only the build-time default. Keep the preference out of API requests.
  const { rememberKey = REMEMBER_KEY_DEFAULT, ...config } = JSON.parse(raw) as
    LLMConfig & { rememberKey?: boolean };
  if (!config.options || typeof config.model !== "string") return null;
  if (rememberKey !== true && config.api_key) {
    config.api_key = "";
    localStorage.setItem(STORAGE_KEY, JSON.stringify({ ...config, rememberKey: false }));
  }
  return { config, rememberKey: rememberKey === true };
}
