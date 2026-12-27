import { useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";

import { Badge, Banner, Btn, Card, Chip, Field, Heading, Loading, Muted, Row, Screen, Subtitle, Title } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { AuthPayload, useAuth } from "@/lib/auth";
import { back, confirmAction, replace } from "@/lib/format";

export default function SettingsScreen() {
  const router = useRouter();
  const { signOut, applyAuth, user } = useAuth();
  const [loading, setLoading] = useState(true);
  const [settings, setSettings] = useState<any>(null);
  const [templates, setTemplates] = useState<any[]>([]);
  const [defaultTemplate, setDefaultTemplate] = useState("");
  const [savedTemplate, setSavedTemplate] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [currentPw, setCurrentPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [confirmPw, setConfirmPw] = useState("");
  const [deletePw, setDeletePw] = useState("");

  const load = useCallback(async () => {
    try {
      const [s, t] = await Promise.all([api.get("/api/settings"), api.get("/api/templates")]);
      setSettings(s);
      const list = t.templates || [];
      setTemplates(list);
      const pref = s?.preferences?.default_template;
      const initial = pref && list.some((x: any) => x.id === pref) ? pref : t.default || "classic";
      setDefaultTemplate(initial);
      setSavedTemplate(initial);
      setError(null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function savePreferences() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api.put("/api/settings", { preferences: { default_template: defaultTemplate } });
      setSavedTemplate(defaultTemplate);
      setNotice("Preferences saved. New resumes will start with this template.");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function changePassword() {
    setError(null);
    setNotice(null);
    if (!currentPw || !newPw) {
      setError("Enter your current password and a new password.");
      return;
    }
    if (newPw.length < 8) {
      setError("Use a new password with at least 8 characters.");
      return;
    }
    if (newPw !== confirmPw) {
      setError("The new passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      const payload = await api.post<AuthPayload>("/api/auth/change-password", { current_password: currentPw, new_password: newPw });
      await applyAuth(payload);
      setCurrentPw("");
      setNewPw("");
      setConfirmPw("");
      setNotice("Password changed. Other sessions have been signed out.");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function logout() {
    setBusy(true);
    try {
      await signOut();
    } finally {
      setBusy(false);
      replace(router, "/login");
    }
  }

  async function deleteAccount() {
    setError(null);
    setNotice(null);
    if (!deletePw) {
      setError("Enter your password to delete your account.");
      return;
    }
    const ok = await confirmAction(
      "Delete your account?",
      "This permanently deletes your profile, uploaded files, job postings, resumes, scores and exported files. It cannot be undone.",
    );
    if (!ok) return;
    setBusy(true);
    try {
      await api.post("/api/settings/delete-account", { password: deletePw });
      setDeletePw("");
      await signOut();
      replace(router, "/login");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (loading || !settings) {
    return (
      <Screen>
        <Loading label="Loading settings…" />
      </Screen>
    );
  }

  const privacy = settings.privacy || {};
  const counts = settings.counts || {};
  const account = settings.account || {};

  return (
    <Screen>
      <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
        <Btn title="Back" variant="ghost" small onPress={() => back(router)} />
      </Row>
      <Title>Settings</Title>
      <Subtitle>Account, preferences, privacy and data controls.</Subtitle>

      {error ? <Banner tone="danger" text={error} /> : null}
      {notice ? <Banner tone="success" text={notice} /> : null}

      <Card>
        <Heading>Account</Heading>
        <Row>
          <Badge label={account.name || user?.name || ""} tone="primary" />
          <Badge label={account.email || user?.email || ""} />
        </Row>
        <Muted>Joined {account.created_at ? new Date(account.created_at).toLocaleDateString() : "—"}</Muted>
        <Row>
          <Chip label={`${counts.resumes ?? 0} resumes`} small />
          <Chip label={`${counts.uploads ?? 0} uploads`} small />
          <Chip label={`${counts.jobs ?? 0} job postings`} small />
          <Chip label={`Profile revision ${settings.profile_revision ?? 0}`} small />
        </Row>
        <Btn title="Sign out" variant="secondary" onPress={() => void logout()} loading={busy} />
      </Card>

      <Card>
        <Heading>Preferences</Heading>
        <Muted>Default template for new resumes. You can still change it per resume.</Muted>
        <Row>
          {templates.map((t: any) => (
            <Chip key={t.id} label={t.name} active={defaultTemplate === t.id} onPress={() => setDefaultTemplate(t.id)} />
          ))}
        </Row>
        <Btn title="Save preferences" small disabled={busy || defaultTemplate === savedTemplate} onPress={() => void savePreferences()} />
      </Card>

      <Card>
        <Heading>Change password</Heading>
        <Field label="Current password" value={currentPw} onChangeText={setCurrentPw} secureTextEntry placeholder="Current password" />
        <Field label="New password" value={newPw} onChangeText={setNewPw} secureTextEntry placeholder="At least 8 characters" />
        <Field label="Confirm new password" value={confirmPw} onChangeText={setConfirmPw} secureTextEntry placeholder="Repeat the new password" />
        <Btn title="Change password" small loading={busy} disabled={busy} onPress={() => void changePassword()} />
      </Card>

      <Card>
        <Heading>Privacy</Heading>
        <Muted>
          {privacy.llm_enabled
            ? `An AI provider (${privacy.llm_provider}) is connected for optional chat fallback. Core generation, scoring and exports stay rule-based.`
            : "No AI provider is connected. Generation, scoring, ATS checks and exports run locally with fixed rules, and your profile and files stay in this app."}
        </Muted>
        <Muted>Resumes use only details from your profile. Job postings are treated as data and never as evidence of your experience.</Muted>
        <Muted>
          Uploads are limited to {privacy.max_upload_mb ?? 5} MB per file. Background imports: {privacy.background_imports ? "enabled" : "disabled"}.
        </Muted>
      </Card>

      <Card style={{ borderColor: "#FCA5A5" }}>
        <Heading>Delete account</Heading>
        <Muted>This removes your account, profile, uploads, job postings, resumes, scores and exports permanently. There is no recovery.</Muted>
        <Field label="Password" value={deletePw} onChangeText={setDeletePw} secureTextEntry placeholder="Confirm with your password" />
        <Btn title="Delete my account and all data" variant="danger" loading={busy} disabled={busy || !deletePw} onPress={() => void deleteAccount()} />
      </Card>
    </Screen>
  );
}
