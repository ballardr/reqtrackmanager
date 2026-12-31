/**
 * Module: pages/ServerSettingsGroups
 *
 * The deployment-wide settings groups of Server Management: Server details,
 * Platform branding, Public sign-up, File uploads and Email. Each is one headed
 * card with one Save (`SettingsForm`); the two pictures and the test email act
 * at once. Each group sends only its own fields (the branding update is
 * partial) and a branding or upload-switch change makes the shell re-read the
 * public settings. An empty text field means "use the built-in value" (null on
 * the server), shown as the placeholder; platform pictures use `BrandingImageField`.
 */
import { useState } from "react";

import { api } from "../api/client";
import { FOOTER_POSITION_LABEL, type FooterPosition, type ServerSettings, type SignupConfig, type SignupMode } from "../api/types";
import { BrandingImageField } from "../components/BrandingImageField";
import { CollapsibleSection } from "../components/CollapsibleSection";
import { CompanyDetailsFields } from "../components/CompanyDetailsFields";
import { ColorField, TextField, ToggleField } from "../components/FormFields";
import { LogoBandField } from "../components/LogoBandField";
import { FormDivider, FormGrid } from "../components/FormGrid";
import { HeadedSection } from "../components/HeadedSection";
import { LabeledSelect } from "../components/LabeledSelect";
import { SettingsForm } from "../components/SettingsForm";
import { Spinner } from "../components/Spinner";
import { StorageLimitField } from "../components/StorageLimitField";
import { WorkLimitField } from "../components/WorkLimitField";
import { useOrgLabel } from "../context/BrandingContext";
import { BRANDING_CHANGED_EVENT } from "../context/brandingEvents";
import { toErrorMessage, useToast } from "../context/ToastContext";
import { t } from "../i18n/strings";
import { useLoadOnChange } from "../hooks/useLoadOnChange";
import { labelOptions } from "../utils/labelOptions";
import { joinStorageLimit, splitStorageLimit, type StorageUnit } from "../utils/storageLimit";
import { parseWorkLimit } from "../utils/workLimit";

const strings = t();

/** Tells the application shell (header title, logo, colour, upload controls) to read the public settings again. */
function announceBrandingChange() {
  window.dispatchEvent(new Event(BRANDING_CHANGED_EVENT));
}

/** The text of an input as the value to store: an empty field is "not set". */
function orNull(value: string): string | null {
  return value.trim() === "" ? null : value;
}

/**
 * The state of one platform picture (logo or login background): upload and removal act at once and end in a toast.
 *
 * @param kind Which picture.
 * @param onSettings Receives the platform settings the server returns after the change.
 * @param uploadedMessage Toast after an upload.
 * @param removedMessage Toast after a removal.
 * @returns Whether a request is running, the last failure, and the two handlers.
 */
function usePlatformImage(
  kind: "logo" | "login_background", onSettings: (settings: ServerSettings) => void, uploadedMessage: string, removedMessage: string,
) {
  const { showToast } = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function run(action: () => Promise<ServerSettings>, message: string) {
    setError(null);
    setBusy(true);
    try {
      onSettings(await action());
      announceBrandingChange();
      showToast(message);
    } catch (err) {
      setError(toErrorMessage(err, strings.common.error));
    } finally {
      setBusy(false);
    }
  }

  return {
    busy,
    error,
    upload: (file: File) => run(() => api.postFile<ServerSettings>("/api/v1/system/branding/image", file, { kind }), uploadedMessage),
    remove: () => run(() => api.delete<ServerSettings>(`/api/v1/system/branding/image?kind=${kind}`), removedMessage),
  };
}

/** The `ServerSettings` fields the Server details form edits and compares against. */
type FooterField =
  | "email_footer_company_name" | "email_footer_website" | "email_footer_address" | "footer_prefix" | "company_id_label" | "company_id"
  | "footer_position";

/**
 * Server details: the platform logo and the company details printed in the page footer and the footer of outgoing email. An organisation
 * that has not set its own shows these (the organisation's own page splits the same way).
 */
export function ServerDetailsTab() {
  const orgLabel = useOrgLabel();
  const [settings, setSettings] = useState<ServerSettings | null>(null);
  const [saved, setSaved] = useState<Pick<ServerSettings, FooterField> | null>(null);
  const [prefix, setPrefix] = useState("");
  const [company, setCompany] = useState("");
  const [website, setWebsite] = useState("");
  const [address, setAddress] = useState("");
  const [companyIdLabel, setCompanyIdLabel] = useState("");
  const [companyId, setCompanyId] = useState("");
  const [position, setPosition] = useState<FooterPosition>("after_content");
  const logo = usePlatformImage("logo", setSettings, strings.serverSettings.logoUploaded, strings.serverSettings.logoRemoved);

  function adopt(s: ServerSettings) {
    setSaved({
      email_footer_company_name: s.email_footer_company_name, email_footer_website: s.email_footer_website, email_footer_address: s.email_footer_address,
      footer_prefix: s.footer_prefix, company_id_label: s.company_id_label, company_id: s.company_id,
      footer_position: s.footer_position,
    });
    setPosition(s.footer_position);
    setPrefix(s.footer_prefix ?? "");
    setCompany(s.email_footer_company_name ?? "");
    setWebsite(s.email_footer_website ?? "");
    setAddress(s.email_footer_address ?? "");
    setCompanyIdLabel(s.company_id_label ?? "");
    setCompanyId(s.company_id ?? "");
  }

  useLoadOnChange(async () => {
    const s = await api.get<ServerSettings>("/api/v1/system/branding");
    setSettings(s);
    adopt(s);
  }, []);

  if (!settings || !saved) return <Spinner />;
  const dirty =
    prefix !== (saved.footer_prefix ?? "") || company !== (saved.email_footer_company_name ?? "") || website !== (saved.email_footer_website ?? "") ||
    address !== (saved.email_footer_address ?? "") || companyIdLabel !== (saved.company_id_label ?? "") || companyId !== (saved.company_id ?? "") ||
    position !== saved.footer_position;

  async function save() {
    const updated = await api.put<ServerSettings>("/api/v1/system/branding", {
      email_footer_company_name: orNull(company),
      email_footer_website: orNull(website),
      email_footer_address: orNull(address),
      footer_prefix: orNull(prefix),
      company_id_label: orNull(companyIdLabel),
      company_id: orNull(companyId),
      footer_position: position,
    });
    setSettings((prev) => (prev ? { ...prev, ...updated } : updated));
    adopt(updated);
    announceBrandingChange();
  }

  return (
    <CollapsibleSection sectionKey="serverManagement.details" title={strings.serverSettings.detailsTitle} help={strings.serverSettings.detailsHint(orgLabel)} collapsible={false}>
      <BrandingImageField
        id="platform-logo-input"
        label={strings.serverSettings.logo}
        fileId={settings.default_logo_file_id}
        platformFileId={null}
        busy={logo.busy}
        onSelect={logo.upload}
        onRemove={logo.remove}
        error={logo.error}
        height={40}
      />
      <FormDivider />
      <HeadedSection title={strings.serverSettings.emailFooterTitle} help={strings.serverSettings.emailFooterHint(orgLabel)}>
        <SettingsForm dirty={dirty} onSave={save} successMessage={strings.serverSettings.detailsSaved}>
          <CompanyDetailsFields
            idPrefix="platform-company"
            value={{ companyName: company, website, address }}
            onChange={(field, text) => ({ companyName: setCompany, website: setWebsite, address: setAddress })[field](text)}
            help={{
              companyName: strings.help.serverEmailFooterCompanyName,
              website: strings.help.serverEmailFooterWebsite,
              address: strings.help.serverEmailFooterAddress,
            }}
            placeholders={{ companyName: strings.appName }}
            leading={(
              <TextField
                help={strings.help.serverFooterPrefix} label={strings.serverSettings.footerPrefix}
                value={prefix} onChange={setPrefix} placeholder={strings.serverSettings.footerPrefixExample}
              />
            )}
            trailing={(
              <>
                <TextField
                  help={strings.help.serverCompanyIdLabel} label={strings.serverSettings.companyIdLabel}
                  value={companyIdLabel} onChange={setCompanyIdLabel} placeholder={strings.serverSettings.companyIdLabelExample}
                />
                <TextField help={strings.help.serverCompanyId} label={strings.serverSettings.companyId} value={companyId} onChange={setCompanyId} />
                <LabeledSelect
                  help={strings.help.serverFooterPosition} label={strings.serverSettings.footerPosition} placeholder={null}
                  value={position} onChange={(value) => setPosition(value as FooterPosition)} options={labelOptions(FOOTER_POSITION_LABEL)} autoWidth
                />
              </>
            )}
          />
        </SettingsForm>
      </HeadedSection>
    </CollapsibleSection>
  );
}

/**
 * Platform branding: header title, the word used for an organisation, accent colour and the login page background.
 * An organisation that has not set its own value shows these.
 */
export function PlatformBrandingTab() {
  const orgLabel = useOrgLabel();
  const [settings, setSettings] = useState<ServerSettings | null>(null);
  const [saved, setSaved] = useState<Pick<ServerSettings, "default_header_title" | "org_label_singular" | "org_label_plural" | "accent_color_hex" | "logo_band_color_hex" | "logo_band_text_color_hex"> | null>(null);
  const [headerTitle, setHeaderTitle] = useState("");
  const [singular, setSingular] = useState("");
  const [plural, setPlural] = useState("");
  const [accent, setAccent] = useState("#475569");
  const [logoBand, setLogoBand] = useState("");
  const [logoBandText, setLogoBandText] = useState("");
  const background = usePlatformImage(
    "login_background", setSettings, strings.serverSettings.loginBackgroundUploaded, strings.serverSettings.loginBackgroundRemoved,
  );

  function adopt(s: ServerSettings) {
    setSaved({ default_header_title: s.default_header_title, org_label_singular: s.org_label_singular, org_label_plural: s.org_label_plural, accent_color_hex: s.accent_color_hex, logo_band_color_hex: s.logo_band_color_hex, logo_band_text_color_hex: s.logo_band_text_color_hex });
    setHeaderTitle(s.default_header_title ?? "");
    setSingular(s.org_label_singular ?? "");
    setPlural(s.org_label_plural ?? "");
    setAccent(s.accent_color_hex);
    setLogoBand(s.logo_band_color_hex ?? "");
    setLogoBandText(s.logo_band_text_color_hex ?? "");
  }

  useLoadOnChange(async () => {
    const s = await api.get<ServerSettings>("/api/v1/system/branding");
    setSettings(s);
    adopt(s);
  }, []);

  if (!settings || !saved) return <Spinner />;
  const dirty =
    headerTitle !== (saved.default_header_title ?? "") || singular !== (saved.org_label_singular ?? "") ||
    plural !== (saved.org_label_plural ?? "") || accent !== saved.accent_color_hex ||
    logoBand !== (saved.logo_band_color_hex ?? "") || logoBandText !== (saved.logo_band_text_color_hex ?? "");

  async function save() {
    const updated = await api.put<ServerSettings>("/api/v1/system/branding", {
      default_header_title: orNull(headerTitle),
      org_label_singular: orNull(singular),
      org_label_plural: orNull(plural),
      accent_color_hex: accent,
      logo_band_color_hex: orNull(logoBand),
      logo_band_text_color_hex: orNull(logoBandText),
    });
    setSettings((prev) => (prev ? { ...prev, ...updated } : updated));
    adopt(updated);
    announceBrandingChange();
  }

  return (
    <CollapsibleSection sectionKey="serverManagement.branding" title={strings.serverSettings.title} help={strings.serverSettings.hint(orgLabel)} collapsible={false}>
      <BrandingImageField
        id="platform-login-background-input"
        label={strings.serverSettings.loginBackground}
        fileId={settings.default_login_background_file_id}
        platformFileId={null}
        busy={background.busy}
        onSelect={background.upload}
        onRemove={background.remove}
        error={background.error}
        height={100}
      />
      <SettingsForm dirty={dirty} onSave={save} successMessage={strings.serverSettings.brandingSaved}>
        <FormGrid minColumn="18rem">
          <TextField help={strings.help.serverHeaderTitle} label={strings.serverSettings.headerTitle} value={headerTitle} onChange={setHeaderTitle} placeholder={strings.appName} />
        </FormGrid>
        <ColorField help={strings.help.serverAccentColor} label={strings.serverSettings.accentColor} value={accent} onChange={setAccent} />
        <LogoBandField
          value={logoBand} onChange={setLogoBand} textValue={logoBandText} onTextChange={setLogoBandText}
          logoFileId={settings.default_logo_file_id} title={headerTitle || strings.appName}
        />
        <FormDivider />
        <HeadedSection title={strings.serverSettings.terminologyTitle}>
          <FormGrid minColumn="18rem">
            <TextField
              help={strings.help.serverOrgLabelSingular} label={strings.serverSettings.orgLabelSingular}
              value={singular} onChange={setSingular} placeholder={strings.serverSettings.orgLabelSingularDefault}
            />
            <TextField
              help={strings.help.serverOrgLabelPlural} label={strings.serverSettings.orgLabelPlural}
              value={plural} onChange={setPlural} placeholder={strings.serverSettings.orgLabelPluralDefault}
            />
          </FormGrid>
        </HeadedSection>
      </SettingsForm>
    </CollapsibleSection>
  );
}

/** Email: a test message through the deployment's mail settings, to confirm outgoing mail works. */
export function TestEmailTab() {
  const { showToast } = useToast();
  const [recipient, setRecipient] = useState("");
  const [sending, setSending] = useState(false);

  async function send() {
    setSending(true);
    try {
      await api.post("/api/v1/system/test-email", recipient ? { to_email: recipient } : {});
      showToast(strings.system.testEmailSent);
    } catch (err) {
      showToast(toErrorMessage(err, strings.common.error), "error");
    } finally {
      setSending(false);
    }
  }

  return (
    <CollapsibleSection sectionKey="serverManagement.email" title={strings.system.emailTab} help={strings.system.testEmailHint} collapsible={false}>
      <div className="row" style={{ alignItems: "flex-end" }}>
        <TextField
          help={strings.help.testEmailRecipient} label={strings.system.testEmailRecipient}
          value={recipient} onChange={setRecipient} inputProps={{ type: "email" }}
        />
        <button className="btn btn-primary" onClick={send} disabled={sending}>
          {sending ? strings.system.testEmailSending : strings.system.testEmail}
        </button>
      </div>
    </CollapsibleSection>
  );
}

/** Public sign-up: whether people can create their own account, with its own Save because it changes who may join. */
export function SignupModeTab() {
  const orgLabel = useOrgLabel();
  const [saved, setSaved] = useState<SignupMode | null>(null);
  const [mode, setMode] = useState<SignupMode>("disabled");

  useLoadOnChange(async () => {
    const c = await api.get<SignupConfig>("/api/v1/system/signup-config");
    setSaved(c.signup_mode);
    setMode(c.signup_mode);
  }, []);

  if (saved === null) return <Spinner />;

  async function save() {
    const c = await api.put<SignupConfig>("/api/v1/system/signup-config", { signup_mode: mode });
    setSaved(c.signup_mode);
  }

  return (
    <CollapsibleSection sectionKey="serverManagement.signup" title={strings.signupSettings.title} help={strings.signupSettings.hint} collapsible={false}>
      <SettingsForm dirty={mode !== saved} onSave={save} successMessage={strings.signupSettings.saved}>
        <LabeledSelect
          help={strings.help.signupMode}
          label={strings.signupSettings.mode}
          value={mode}
          onChange={(next) => setMode(next as SignupMode)}
          options={[
            { value: "disabled", label: strings.signupSettings.modeDisabled },
            { value: "always_on", label: strings.signupSettings.modeAlwaysOn(orgLabel) },
            { value: "org_specified", label: strings.signupSettings.modeOrgSpecified(orgLabel) },
          ]}
          placeholder={null}
        />
      </SettingsForm>
    </CollapsibleSection>
  );
}

/**
 * The deployment-wide file upload switch and the default storage limit of organisations that have none of their own.
 * Off stops new files only; existing files stay readable and deletable (`services.files.assert_uploads_allowed`).
 * The value is read from the public branding read every page already makes, and the shell is told to read it again
 * after a save.
 */
export function FileUploadsTab() {
  const [saved, setSaved] = useState<{ enabled: boolean; amount: string; unit: StorageUnit } | null>(null);
  const [enabled, setEnabled] = useState(true);
  const [limitAmount, setLimitAmount] = useState("");
  const [limitUnit, setLimitUnit] = useState<StorageUnit>("GB");

  useLoadOnChange(async () => {
    const [settings, defaults] = await Promise.all([
      api.get<ServerSettings>("/api/v1/system/branding"),
      api.get<{ default_storage_quota_bytes: number | null }>("/api/v1/system/default-storage-quota"),
    ]);
    const parts = splitStorageLimit(defaults.default_storage_quota_bytes);
    setSaved({ enabled: settings.file_uploads_enabled, amount: parts.amount, unit: parts.unit });
    setEnabled(settings.file_uploads_enabled);
    setLimitAmount(parts.amount);
    setLimitUnit(parts.unit);
  }, []);

  if (saved === null) return <Spinner />;
  const dirty = enabled !== saved.enabled || limitAmount !== saved.amount || limitUnit !== saved.unit;

  async function save() {
    const limit = joinStorageLimit(limitAmount, limitUnit);
    if (limit === undefined) throw new Error(strings.orgStorage.invalidLimit);
    await api.put("/api/v1/system/file-uploads", { file_uploads_enabled: enabled });
    await api.put("/api/v1/system/default-storage-quota", { default_storage_quota_bytes: limit });
    setSaved({ enabled, amount: limitAmount, unit: limitUnit });
    announceBrandingChange();
  }

  return (
    <div className="stack">
    <CollapsibleSection sectionKey="serverManagement.files" title={strings.fileUploads.title} collapsible={false}>
      <SettingsForm dirty={dirty} onSave={save} successMessage={strings.fileUploads.saved}>
        <ToggleField label={strings.fileUploads.enabled} checked={enabled} onChange={setEnabled} help={strings.help.fileUploadsEnabled} />
        <StorageLimitField
          label={strings.fileUploads.defaultLimit} amount={limitAmount} unit={limitUnit} placeholder={strings.fileUploads.defaultLimitNone}
          onAmountChange={setLimitAmount} onUnitChange={setLimitUnit} help={strings.help.defaultStorageLimit}
        />
      </SettingsForm>
    </CollapsibleSection>
    <DefaultWorkLimitSection />
    </div>
  );
}

/** The limit on large operations of organisations that have none of their own (`services.heavy_work`). */
function DefaultWorkLimitSection() {
  const [saved, setSaved] = useState<string | null>(null);
  const [limit, setLimit] = useState("");

  useLoadOnChange(async () => {
    const { default_work_limit: value } = await api.get<{ default_work_limit: number | null }>("/api/v1/system/default-work-limit");
    const text = value === null ? "" : String(value);
    setSaved(text);
    setLimit(text);
  }, []);

  if (saved === null) return <Spinner />;

  async function save() {
    const value = parseWorkLimit(limit);
    if (value === undefined) throw new Error(strings.workLimit.invalid);
    await api.put("/api/v1/system/default-work-limit", { default_work_limit: value });
    setSaved(limit);
  }

  return (
    <CollapsibleSection sectionKey="serverManagement.workLimit" title={strings.workLimit.section} collapsible={false}>
      <SettingsForm dirty={limit !== saved} onSave={save} successMessage={strings.workLimit.saved} saveName={strings.workLimit.saveDefault}>
        <WorkLimitField
          label={strings.workLimit.defaultLimit} value={limit} onChange={setLimit} placeholder={strings.workLimit.placeholderNone}
          help={strings.help.defaultWorkLimit}
        />
      </SettingsForm>
    </CollapsibleSection>
  );
}
