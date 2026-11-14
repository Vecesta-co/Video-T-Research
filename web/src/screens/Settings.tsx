// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Settings screen: profiles, slots, credentials, hardware, and diagnostics. */

import { useEffect, useMemo, useState, type ReactNode } from "react";

import { useApp } from "../app-context";
import {
  ApiError,
  deleteKey,
  getDoctor,
  getKeys,
  saveKey,
  testProvider,
  updateSettings,
} from "../lib/api";
import { titleCase } from "../lib/format";
import type {
  DoctorReport,
  KeyInfo,
  ProfileName,
  ProviderInfo,
  ProviderTestResult,
  SlotName,
} from "../types";
import { Icon, type IconName } from "../components/Icons";
import {
  Badge,
  Button,
  Card,
  CopyButton,
  Field,
  Select,
  Spinner,
  TextArea,
  TextInput,
  cx,
} from "../components/ui";

const PROFILES: ProfileName[] = ["auto", "lite", "standard", "pro", "max"];

const SLOT_META: Array<{
  name: SlotName;
  label: string;
  description: string;
  icon: IconName;
  placeholder: string;
}> = [
  {
    name: "stt",
    label: "Speech to text",
    description: "Transcribes audio chunks. Local faster-whisper or fake providers.",
    icon: "mic",
    placeholder: "e.g. tiny, base, small, medium",
  },
  {
    name: "vision",
    label: "Vision",
    description: "Describes evidence frames and reads on-screen text.",
    icon: "eye",
    placeholder: "e.g. qwen3-vl:4b",
  },
  {
    name: "reasoning",
    label: "Reasoning",
    description: "Synthesizes the report and answers grounded questions.",
    icon: "brain",
    placeholder: "e.g. qwen3:4b",
  },
  {
    name: "embedding",
    label: "Embeddings",
    description: "Indexes Moments for hybrid semantic retrieval.",
    icon: "database",
    placeholder: "e.g. nomic-embed-text",
  },
];

interface SlotDraft {
  provider: string;
  model: string;
}

function messageFor(error: unknown): string {
  if (error instanceof ApiError) {
    return error.hint ? `${error.message} ${error.hint}` : error.message;
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}

function providerSupports(provider: ProviderInfo, slot: SlotName): boolean {
  if (provider.name === "fake") {
    return true;
  }
  if (slot === "stt") {
    return Boolean(provider.default_models.stt) || provider.name === "faster-whisper";
  }
  if (slot === "vision") {
    return provider.supports_vision;
  }
  if (slot === "embedding") {
    return provider.supports_embeddings;
  }
  return Boolean(provider.default_models.reasoning);
}

function statusTone(status: string): "accent" | "warning" | "danger" | "neutral" {
  if (status === "ok") {
    return "accent";
  }
  if (status === "warn") {
    return "warning";
  }
  if (status === "fail") {
    return "danger";
  }
  return "neutral";
}

function Section({
  title,
  description,
  children,
  actions,
  icon,
}: {
  title: string;
  description: string;
  children: ReactNode;
  actions?: ReactNode;
  icon: IconName;
}) {
  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-5 py-4 sm:px-6">
        <div className="flex min-w-0 items-start gap-3">
          <span className="grid h-9 w-9 shrink-0 place-items-center rounded-xl border border-line bg-surface-raised text-accent">
            <Icon name={icon} className="h-[18px] w-[18px]" />
          </span>
          <div className="min-w-0">
            <h2 className="text-base font-semibold text-text">{title}</h2>
            <p className="mt-0.5 text-xs leading-5 text-muted">{description}</p>
          </div>
        </div>
        {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
      </div>
      <div className="p-5 sm:p-6">{children}</div>
    </Card>
  );
}

export function SettingsScreen() {
  const { settings, hardware, refreshSettings, refreshHardware, notify } = useApp();
  const [profile, setProfile] = useState<ProfileName>(settings?.profile ?? "auto");
  const [offline, setOffline] = useState(settings?.offline ?? true);
  const [allowHosts, setAllowHosts] = useState((settings?.allow_private_hosts ?? []).join("\n"));
  const [cookiesFromBrowser, setCookiesFromBrowser] = useState(
    settings?.yt_dlp_cookies_from_browser ?? "",
  );
  const [jsRuntime, setJsRuntime] = useState(settings?.yt_dlp_js_runtime ?? "auto");
  const [slots, setSlots] = useState<Record<SlotName, SlotDraft>>({
    stt: { provider: "auto", model: "" },
    vision: { provider: "auto", model: "" },
    reasoning: { provider: "auto", model: "" },
    embedding: { provider: "auto", model: "" },
  });
  const [savingConfig, setSavingConfig] = useState(false);
  const [savingSlots, setSavingSlots] = useState(false);
  const [testing, setTesting] = useState<SlotName | null>(null);
  const [testResults, setTestResults] = useState<Partial<Record<SlotName, ProviderTestResult>>>({});
  const [keys, setKeys] = useState<KeyInfo[]>([]);
  const [keyInputs, setKeyInputs] = useState<Record<string, string>>({});
  const [keyBusy, setKeyBusy] = useState<string | null>(null);
  const [doctor, setDoctor] = useState<DoctorReport | null>(null);
  const [doctorLoading, setDoctorLoading] = useState(false);
  const [doctorError, setDoctorError] = useState<string | null>(null);

  useEffect(() => {
    document.title = "Settings — Video-T-Research";
  }, []);

  useEffect(() => {
    if (!settings) {
      return;
    }
    setProfile(settings.profile);
    setOffline(settings.offline);
    setAllowHosts(settings.allow_private_hosts.join("\n"));
    setCookiesFromBrowser(settings.yt_dlp_cookies_from_browser ?? "");
    setJsRuntime(settings.yt_dlp_js_runtime ?? "auto");
    setSlots({
      stt: {
        provider: settings.slots.stt.provider,
        model: settings.slots.stt.model ?? "",
      },
      vision: {
        provider: settings.slots.vision.provider,
        model: settings.slots.vision.model ?? "",
      },
      reasoning: {
        provider: settings.slots.reasoning.provider,
        model: settings.slots.reasoning.model ?? "",
      },
      embedding: {
        provider: settings.slots.embedding.provider,
        model: settings.slots.embedding.model ?? "",
      },
    });
  }, [settings]);

  useEffect(() => {
    let active = true;
    void getKeys()
      .then((payload) => {
        if (active) {
          setKeys(payload.keys);
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, []);

  const providers = settings?.providers ?? [];
  const providerByName = useMemo(() => {
    const map = new Map<string, ProviderInfo>();
    for (const provider of providers) {
      map.set(provider.name, provider);
    }
    return map;
  }, [providers]);

  const saveConfig = async () => {
    setSavingConfig(true);
    try {
      await updateSettings({
        profile,
        offline,
        allow_private_hosts: allowHosts
          .split(/\r?\n|,/)
          .map((host) => host.trim())
          .filter(Boolean),
        yt_dlp_cookies_from_browser: cookiesFromBrowser.trim(),
        yt_dlp_js_runtime: jsRuntime,
      });
      await Promise.all([refreshSettings(), refreshHardware()]);
      notify("Profile and privacy settings saved.", "success");
    } catch (error) {
      notify(messageFor(error), "error");
    } finally {
      setSavingConfig(false);
    }
  };

  const saveSlots = async () => {
    setSavingSlots(true);
    try {
      await updateSettings({
        slots: {
          stt: { provider: slots.stt.provider, model: slots.stt.model.trim() || null },
          vision: { provider: slots.vision.provider, model: slots.vision.model.trim() || null },
          reasoning: {
            provider: slots.reasoning.provider,
            model: slots.reasoning.model.trim() || null,
          },
          embedding: {
            provider: slots.embedding.provider,
            model: slots.embedding.model.trim() || null,
          },
        },
      });
      await refreshSettings();
      setTestResults({});
      notify("Model slots saved. New jobs will use them.", "success");
    } catch (error) {
      notify(messageFor(error), "error");
    } finally {
      setSavingSlots(false);
    }
  };

  const runTest = async (slot: SlotName) => {
    setTesting(slot);
    try {
      const result = await testProvider(slot);
      setTestResults((current) => ({ ...current, [slot]: result }));
      if (result.ok) {
        notify(`${titleCase(slot)} provider responded.`, "success");
      } else {
        notify(`${titleCase(slot)} test failed: ${result.detail ?? "unknown error"}`, "error");
      }
    } catch (error) {
      notify(messageFor(error), "error");
    } finally {
      setTesting(null);
    }
  };

  const storeKey = async (provider: string) => {
    const value = (keyInputs[provider] ?? "").trim();
    if (!value) {
      return;
    }
    setKeyBusy(provider);
    try {
      const payload = await saveKey(provider, value);
      setKeys(payload.keys);
      setKeyInputs((current) => ({ ...current, [provider]: "" }));
      await refreshSettings();
      notify(`${titleCase(provider)} key stored locally.`, "success");
    } catch (error) {
      notify(messageFor(error), "error");
    } finally {
      setKeyBusy(null);
    }
  };

  const removeKey = async (provider: string) => {
    setKeyBusy(provider);
    try {
      const payload = await deleteKey(provider);
      setKeys(payload.keys);
      await refreshSettings();
      notify(`${titleCase(provider)} key removed.`, "info");
    } catch (error) {
      notify(messageFor(error), "error");
    } finally {
      setKeyBusy(null);
    }
  };

  const runDoctor = async () => {
    setDoctorLoading(true);
    setDoctorError(null);
    try {
      setDoctor(await getDoctor(profile));
    } catch (error) {
      setDoctorError(messageFor(error));
    } finally {
      setDoctorLoading(false);
    }
  };

  const configuredCount = keys.filter((key) => key.configured).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-accent">
            Configuration
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-text sm:text-3xl">
            Settings
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-6 text-muted">
            Choose hardware profiles, map each capability to a provider, and verify the machine.
            Nothing here leaves your computer.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Badge tone={offline ? "accent" : "warning"}>
            <Icon name="shield" className="h-3 w-3" />
            {offline ? "Offline mode" : "Network allowed"}
          </Badge>
          {settings?.fake_providers ? <Badge tone="warning">Fake providers</Badge> : null}
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.5fr)_minmax(300px,0.7fr)]">
        <Section
          icon="sparkles"
          title="Profile & privacy"
          description="Profiles tune frame budgets, context windows, and local model defaults."
          actions={
            <Button
              variant="primary"
              size="sm"
              loading={savingConfig}
              onClick={() => void saveConfig()}
            >
              Save
            </Button>
          }
        >
          <div className="grid gap-5 sm:grid-cols-2">
            <Field
              label="Hardware profile"
              htmlFor="settings-profile"
              hint={
                settings?.profile_info
                  ? `Recommended: ${titleCase(settings.profile_info.recommended)}. ${settings.profile_info.reason}`
                  : "Auto picks the best profile for this machine."
              }
            >
              <Select
                id="settings-profile"
                value={profile}
                onChange={(event) => setProfile(event.target.value as ProfileName)}
              >
                {PROFILES.map((option) => (
                  <option key={option} value={option}>
                    {titleCase(option)}
                  </option>
                ))}
              </Select>
            </Field>

            <label className="flex cursor-pointer items-start justify-between gap-4 rounded-xl border border-line bg-surface-raised/50 p-3">
              <span>
                <span className="block text-xs font-semibold uppercase tracking-wider text-muted">
                  Offline mode
                </span>
                <span className="mt-1 block text-xs leading-5 text-muted">
                  Block every non-loopback request. Cloud providers stay unreachable.
                </span>
              </span>
              <input
                type="checkbox"
                checked={offline}
                onChange={(event) => setOffline(event.target.checked)}
                className="peer sr-only"
              />
              <span
                aria-hidden="true"
                className={cx(
                  "mt-0.5 flex h-6 w-11 shrink-0 items-center rounded-full border p-0.5 transition",
                  offline ? "border-accent/50 bg-accent" : "border-line bg-surface",
                )}
              >
                <span
                  className={cx(
                    "h-4 w-4 rounded-full bg-background shadow-sm transition",
                    offline ? "translate-x-5" : "translate-x-0",
                  )}
                />
              </span>
            </label>
          </div>

          <div className="mt-5">
            <Field
              label="Allow-listed hosts"
              htmlFor="allow-hosts"
              hint="One hostname per line. Loopback is always allowed when offline mode is on; public hosts remain blocked."
            >
              <TextArea
                id="allow-hosts"
                value={allowHosts}
                onChange={(event) => setAllowHosts(event.target.value)}
                placeholder={"media.example.com\n192.168.1.20"}
                rows={3}
                spellCheck={false}
                className="font-mono text-xs"
              />
            </Field>
          </div>

          <div className="mt-5 rounded-xl border border-line bg-surface-raised/40 p-4">
            <div className="flex items-start gap-3">
              <Icon name="download" className="mt-0.5 h-4 w-4 shrink-0 text-accent" />
              <div className="min-w-0">
                <h3 className="text-sm font-semibold text-text">URL ingest and YouTube</h3>
                <p className="mt-1 text-xs leading-5 text-muted">
                  yt-dlp needs an up-to-date version, a JavaScript runtime (Deno is recommended),
                  and the yt-dlp-ejs component for some YouTube formats. Doctor reports each
                  missing piece. If a site still refuses, download the file yourself and upload
                  it.
                </p>
              </div>
            </div>
            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              <Field
                label="JavaScript runtime"
                htmlFor="js-runtime"
                hint="Auto uses Deno, then Node, Bun, or QuickJS. Install one with the command doctor prints."
              >
                <Select
                  id="js-runtime"
                  value={jsRuntime}
                  onChange={(event) => setJsRuntime(event.target.value)}
                >
                  {["auto", "deno", "node", "bun", "qjs", "none"].map((option) => (
                    <option key={option} value={option}>
                      {titleCase(option)}
                    </option>
                  ))}
                </Select>
              </Field>
              <Field
                label="Browser cookies (optional)"
                htmlFor="cookies-browser"
                hint="Off by default. A selector only, e.g. firefox or chrome:Default. Cookie contents are read by yt-dlp and never logged, copied, or stored by this app."
              >
                <TextInput
                  id="cookies-browser"
                  value={cookiesFromBrowser}
                  onChange={(event) => setCookiesFromBrowser(event.target.value)}
                  placeholder="off"
                  spellCheck={false}
                  autoComplete="off"
                  className="font-mono text-xs"
                />
              </Field>
            </div>
            <p className="mt-3 rounded-lg border border-line bg-background/50 px-3 py-2 text-[11px] leading-5 text-muted">
              <strong className="font-semibold text-text">Your rights:</strong> only process video
              you own or have permission to use. This app does not bypass logins, paywalls, DRM, or
              region blocks. Prefer a local file when a site refuses access.
            </p>
          </div>

          {settings?.profile_info.warnings.length ? (
            <ul className="mt-4 space-y-1.5 rounded-xl border border-warning/30 bg-warning/5 px-3 py-2.5">
              {settings.profile_info.warnings.map((warning) => (
                <li key={warning} className="flex items-start gap-2 text-[11px] leading-5 text-warning">
                  <Icon name="alert" className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                  {warning}
                </li>
              ))}
            </ul>
          ) : null}
        </Section>

        <Card className="p-5 sm:p-6">
          <div className="flex items-start justify-between gap-3">
            <div>
              <h2 className="text-base font-semibold text-text">This machine</h2>
              <p className="mt-0.5 text-xs text-muted">Detected at startup, cached locally.</p>
            </div>
            <Badge tone="accent">{hardware ? titleCase(hardware.effective_profile) : "Detecting"}</Badge>
          </div>
          <dl className="mt-4 space-y-3 text-xs">
            <div className="flex items-center justify-between gap-3">
              <dt className="text-muted">System</dt>
              <dd className="text-right font-medium text-text">
                {hardware ? `${hardware.system} ${hardware.machine}` : "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-3">
              <dt className="text-muted">CPU / RAM</dt>
              <dd className="text-right font-medium text-text">
                {hardware ? `${hardware.cpu_cores} cores · ${hardware.ram_gb} GB` : "—"}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-3">
              <dt className="text-muted">GPU</dt>
              <dd className="max-w-[65%] text-right font-medium text-text">
                {hardware?.gpu_names.length ? hardware.gpu_names.join(", ") : "CPU inference"}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-3">
              <dt className="text-muted">Recommended</dt>
              <dd className="text-right font-medium text-text">
                {hardware ? titleCase(hardware.recommended_profile) : "—"}
              </dd>
            </div>
          </dl>
          {hardware?.reason ? (
            <p className="mt-3 rounded-lg border border-line bg-surface-raised/50 px-3 py-2 text-[11px] leading-5 text-muted">
              {hardware.reason}
            </p>
          ) : null}
          <Button
            variant="secondary"
            size="sm"
            icon="activity"
            className="mt-4"
            loading={doctorLoading}
            onClick={() => void runDoctor()}
          >
            Run doctor
          </Button>
        </Card>
      </div>

      <Section
        icon="layers"
        title="Model slots"
        description="Each capability resolves independently. Auto follows the active profile; overrides only apply where you set them."
        actions={
          <Button
            variant="primary"
            size="sm"
            loading={savingSlots}
            onClick={() => void saveSlots()}
          >
            Save slots
          </Button>
        }
      >
        <div className="space-y-3">
          {SLOT_META.map((meta) => {
            const selected = slots[meta.name];
            const resolved = settings?.slots[meta.name];
            const result = testResults[meta.name];
            const options = providers.filter((provider) => providerSupports(provider, meta.name));
            const provider = providerByName.get(selected.provider);
            const defaultModel =
              provider?.default_models[meta.name as keyof ProviderInfo["default_models"]] ?? "";
            return (
              <div
                key={meta.name}
                className="rounded-xl border border-line bg-surface-raised/30 p-3 sm:p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex items-start gap-2.5">
                    <span className="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-line bg-surface text-accent">
                      <Icon name={meta.icon} className="h-4 w-4" />
                    </span>
                    <div>
                      <h3 className="text-sm font-semibold text-text">{meta.label}</h3>
                      <p className="mt-0.5 text-[11px] leading-5 text-muted">{meta.description}</p>
                    </div>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    {resolved?.error ? (
                      <Badge tone="danger">Unresolved</Badge>
                    ) : resolved?.resolved_provider ? (
                      <Badge tone="accent">
                        {resolved.resolved_provider} · {resolved.resolved_model}
                      </Badge>
                    ) : null}
                    <Button
                      size="sm"
                      variant="secondary"
                      icon="activity"
                      loading={testing === meta.name}
                      onClick={() => void runTest(meta.name)}
                    >
                      Test
                    </Button>
                  </div>
                </div>

                <div className="mt-3 grid gap-3 sm:grid-cols-[minmax(0,0.8fr)_minmax(0,1.2fr)]">
                  <Field label="Provider" htmlFor={`slot-${meta.name}-provider`}>
                    <Select
                      id={`slot-${meta.name}-provider`}
                      value={selected.provider}
                      onChange={(event) =>
                        setSlots((current) => ({
                          ...current,
                          [meta.name]: { ...current[meta.name], provider: event.target.value },
                        }))
                      }
                    >
                      <option value="auto">Auto (profile default)</option>
                      {options.map((option) => (
                        <option key={option.name} value={option.name}>
                          {option.label}
                        </option>
                      ))}
                    </Select>
                  </Field>
                  <Field
                    label="Model override"
                    htmlFor={`slot-${meta.name}-model`}
                    hint={
                      defaultModel
                        ? `Leave blank for the provider default (${defaultModel}).`
                        : "Leave blank to use the resolved default for this profile."
                    }
                  >
                    <TextInput
                      id={`slot-${meta.name}-model`}
                      value={selected.model}
                      onChange={(event) =>
                        setSlots((current) => ({
                          ...current,
                          [meta.name]: { ...current[meta.name], model: event.target.value },
                        }))
                      }
                      placeholder={defaultModel || meta.placeholder}
                      spellCheck={false}
                      className="font-mono text-xs"
                    />
                  </Field>
                </div>

                {result ? (
                  <div
                    className={cx(
                      "mt-3 flex items-start gap-2 rounded-lg border px-3 py-2 text-[11px] leading-5",
                      result.ok
                        ? "border-accent/30 bg-accent-soft/60 text-text"
                        : "border-danger/30 bg-danger/5 text-danger",
                    )}
                    role="status"
                  >
                    <Icon
                      name={result.ok ? "check" : "alert"}
                      className={cx("mt-0.5 h-3.5 w-3.5 shrink-0", result.ok ? "text-accent" : "text-danger")}
                    />
                    <span>
                      <strong>{result.ok ? "Ready" : "Failed"}</strong>
                      {result.provider ? ` · ${result.provider} / ${result.model}` : ""}
                      {result.detail ? ` — ${result.detail}` : ""}
                      {result.hint ? ` ${result.hint}` : ""}
                    </span>
                  </div>
                ) : null}
                {resolved?.error ? (
                  <p className="mt-2 text-[11px] leading-5 text-danger">{resolved.error}</p>
                ) : null}
              </div>
            );
          })}
        </div>
      </Section>

      <Section
        icon="key"
        title="Providers & API keys"
        description="Keys live in the OS keyring, or a 0600 fallback file. They are never returned to this page or written to logs."
        actions={<Badge tone="neutral">{configuredCount} configured</Badge>}
      >
        <div className="space-y-3">
          {keys.map((key) => {
            const provider = providerByName.get(key.provider);
            return (
              <div
                key={key.provider}
                className="rounded-xl border border-line bg-surface-raised/30 p-3 sm:p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold text-text">{key.label}</h3>
                      <Badge tone={key.configured ? "accent" : "neutral"}>
                        {key.configured ? "Key stored" : "No key"}
                      </Badge>
                      {provider?.kind ? <Badge tone="neutral">{titleCase(provider.kind)}</Badge> : null}
                    </div>
                    <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                      {provider?.base_url ? (
                        <code className="break-all font-mono">{provider.base_url}</code>
                      ) : null}
                      {provider?.docs_url ? (
                        <a
                          href={provider.docs_url}
                          target="_blank"
                          rel="noreferrer noopener"
                          className="inline-flex items-center gap-1 rounded text-accent transition hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                        >
                          Docs <Icon name="external" className="h-3 w-3" />
                        </a>
                      ) : null}
                    </div>
                  </div>
                  <div className="flex w-full items-center gap-2 sm:w-auto">
                    <TextInput
                      type="password"
                      autoComplete="off"
                      value={keyInputs[key.provider] ?? ""}
                      onChange={(event) =>
                        setKeyInputs((current) => ({
                          ...current,
                          [key.provider]: event.target.value,
                        }))
                      }
                      placeholder={key.configured ? "Paste to replace" : "Paste API key"}
                      className="min-w-0 flex-1 font-mono text-xs sm:w-56"
                      aria-label={`${key.label} API key`}
                    />
                    <Button
                      size="sm"
                      variant="primary"
                      loading={keyBusy === key.provider}
                      disabled={!keyInputs[key.provider]?.trim()}
                      onClick={() => void storeKey(key.provider)}
                    >
                      Save
                    </Button>
                    {key.configured ? (
                      <Button
                        size="sm"
                        variant="danger"
                        disabled={keyBusy === key.provider}
                        onClick={() => void removeKey(key.provider)}
                        aria-label={`Remove ${key.label} key`}
                      >
                        Remove
                      </Button>
                    ) : null}
                  </div>
                </div>
              </div>
            );
          })}
          {!keys.length ? (
            <p className="text-xs text-muted">
              Provider metadata is loading, or no provider needs a key.
            </p>
          ) : null}
        </div>
        <p className="mt-3 flex items-start gap-2 text-[11px] leading-5 text-muted">
          <Icon name="shield" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
          Offline mode blocks cloud providers even when a key is stored. Use provider tests above
          to verify a local endpoint.
        </p>
      </Section>

      {doctor || doctorError || doctorLoading ? (
        <Section
          icon="wrench"
          title="Doctor"
          description={
            doctor
              ? `Video-T-Research ${doctor.version} · Python ${doctor.python} · ${doctor.platform}`
              : "Diagnostics check media tools, Ollama, models, and GPU visibility."
          }
          actions={
            <Button
              size="sm"
              variant="secondary"
              icon="refresh"
              loading={doctorLoading}
              onClick={() => void runDoctor()}
            >
              Re-run
            </Button>
          }
        >
          {doctorLoading ? (
            <div className="flex items-center gap-2 py-8 text-sm text-muted">
              <Spinner className="h-4 w-4" /> Inspecting the machine…
            </div>
          ) : doctorError ? (
            <p className="rounded-lg border border-danger/30 bg-danger/5 px-3 py-2 text-xs text-danger">
              {doctorError}
            </p>
          ) : doctor ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone="accent">Active {titleCase(doctor.active_profile)}</Badge>
                <Badge tone="neutral">Recommended {titleCase(doctor.recommended_profile)}</Badge>
                <Badge tone={doctor.failures.length ? "danger" : "accent"}>
                  {doctor.failures.length ? `${doctor.failures.length} blocking` : "No blockers"}
                </Badge>
                <Badge tone="neutral">{doctor.offline ? "Offline" : "Network on"}</Badge>
              </div>
              <ul className="divide-y divide-line">
                {doctor.checks.map((check) => (
                  <li key={check.name} className="flex items-start gap-3 py-2.5">
                    <Badge tone={statusTone(check.status)} className="mt-0.5 shrink-0">
                      {check.status.toUpperCase()}
                    </Badge>
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-text">{check.name}</p>
                      <p className="mt-0.5 break-words text-[11px] leading-5 text-muted">
                        {check.detail}
                      </p>
                      {check.hint ? (
                        <p className="mt-0.5 break-words text-[11px] leading-5 text-accent">
                          → {check.hint}
                        </p>
                      ) : null}
                    </div>
                  </li>
                ))}
              </ul>
              {doctor.failures.length ? (
                <div className="rounded-xl border border-danger/30 bg-danger/5 px-3 py-2.5">
                  <p className="text-xs font-semibold text-danger">Blocking problems</p>
                  <ul className="mt-1 space-y-1">
                    {doctor.failures.map((failure) => (
                      <li key={failure} className="text-[11px] leading-5 text-danger">
                        {failure}
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {doctor.pull_commands.length ? (
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-muted">
                    Next steps
                  </p>
                  <ul className="mt-2 space-y-1.5">
                    {doctor.pull_commands.map((command) => (
                      <li
                        key={command}
                        className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-line bg-background px-2.5 py-1.5"
                      >
                        <code className="break-all font-mono text-[11px] text-text">{command}</code>
                        <CopyButton text={command} label="Copy" />
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </div>
          ) : null}
        </Section>
      ) : null}

      <Card className="p-5 sm:p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h2 className="flex items-center gap-2 text-base font-semibold text-text">
              <Icon name="folder" className="h-4 w-4 text-accent" />
              Local data
            </h2>
            <p className="mt-1 text-xs leading-5 text-muted">
              Media, artifacts, and the SQLite catalog stay under this folder. Back it up by copying
              the folder; there is no cloud state.
            </p>
          </div>
          <Badge tone={settings?.fake_providers ? "warning" : "accent"}>
            {settings?.fake_providers ? "Fake providers active" : "No telemetry"}
          </Badge>
        </div>
        <dl className="mt-4 grid gap-3 text-xs sm:grid-cols-2">
          <div className="rounded-lg border border-line bg-surface-raised/40 p-3">
            <dt className="text-[10px] uppercase tracking-wider text-muted">Data directory</dt>
            <dd className="mt-1 break-all font-mono text-[11px] text-text">{settings?.data_dir ?? "—"}</dd>
          </div>
          <div className="rounded-lg border border-line bg-surface-raised/40 p-3">
            <dt className="text-[10px] uppercase tracking-wider text-muted">Config file</dt>
            <dd className="mt-1 break-all font-mono text-[11px] text-text">
              {settings?.config_file ?? "—"}
            </dd>
          </div>
          <div className="rounded-lg border border-line bg-surface-raised/40 p-3">
            <dt className="text-[10px] uppercase tracking-wider text-muted">Server bind</dt>
            <dd className="mt-1 font-mono text-[11px] text-text">
              {settings ? `${settings.host}:${settings.port}` : "127.0.0.1:8765"}
            </dd>
          </div>
          <div className="rounded-lg border border-line bg-surface-raised/40 p-3">
            <dt className="text-[10px] uppercase tracking-wider text-muted">Catalog</dt>
            <dd className="mt-1 font-mono text-[11px] text-text">catalog.db · FTS5 + vectors</dd>
          </div>
        </dl>
      </Card>
    </div>
  );
}
