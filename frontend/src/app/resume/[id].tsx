import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useMemo, useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { ChatTab } from "@/components/resume/ChatTab";
import { ContentTab } from "@/components/resume/ContentTab";
import { EditTab } from "@/components/resume/EditTab";
import { OverviewTab } from "@/components/resume/OverviewTab";
import { Badge, Banner, Btn, Chip, Field, Loading, ModalSheet, Muted, Row, Screen } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { downloadExportFile } from "@/lib/files";
import { back, confirmAction, kindLabel, replace } from "@/lib/format";
import { pendingFromChat } from "@/lib/resume";
import { C, S } from "@/theme";

type TabKey = "overview" | "content" | "edit" | "chat";

export default function ResumeEditorScreen() {
  const params = useLocalSearchParams<{ id?: string }>();
  const resumeId = String(params.id || "");
  const router = useRouter();

  const [resume, setResume] = useState<any>(null);
  const [scores, setScores] = useState<any>(null);
  const [suggestions, setSuggestions] = useState<any[]>([]);
  const [templates, setTemplates] = useState<any[]>([]);
  const [profile, setProfile] = useState<any>(null);
  const [versions, setVersions] = useState<any[]>([]);
  const [exports, setExports] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [tab, setTab] = useState<TabKey>("overview");
  const [renameOpen, setRenameOpen] = useState(false);
  const [renameText, setRenameText] = useState("");

  const refreshBundle = useCallback(async () => {
    const res = await api.get(`/api/resumes/${resumeId}`);
    setResume(res.resume);
    setScores(res.scores);
    setSuggestions(res.suggestions || []);
  }, [resumeId]);

  const loadAll = useCallback(async () => {
    try {
      const [r, t, p, v, e] = await Promise.all([
        api.get(`/api/resumes/${resumeId}`),
        api.get("/api/templates"),
        api.get("/api/profile"),
        api.get(`/api/resumes/${resumeId}/versions`),
        api.get(`/api/resumes/${resumeId}/exports`),
      ]);
      setResume(r.resume);
      setScores(r.scores);
      setSuggestions(r.suggestions || []);
      setTemplates(t.templates || []);
      setProfile(p.profile);
      setVersions(v.versions || []);
      setExports(e.exports || []);
      setError(null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
      setRefreshing(false);
      setBusy(false);
    }
  }, [resumeId]);

  useFocusEffect(
    useCallback(() => {
      void loadAll();
    }, [loadAll]),
  );

  async function perform(action: () => Promise<string | null | void>, fallbackError?: string) {
    if (busy) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const message = await action();
      if (typeof message === "string" && message) setNotice(message);
    } catch (e: any) {
      setError(errorMessage(e) || fallbackError || "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const pendingCount = useMemo(() => pendingFromChat(resume?.chat || []).length, [resume]);

  async function applyOps(ops: any[], description?: string) {
    await perform(async () => {
      const res = await api.post(`/api/resumes/${resumeId}/edit`, { ops, description });
      await refreshBundle();
      const desc = (res.descriptions || []).filter(Boolean).slice(0, 3).join("; ");
      return desc ? `Updated: ${desc}.` : "Resume updated.";
    });
  }

  async function undo() {
    await perform(async () => {
      await api.post(`/api/resumes/${resumeId}/undo`, {});
      await refreshBundle();
      return "Undid the last change.";
    });
  }

  async function redo() {
    await perform(async () => {
      await api.post(`/api/resumes/${resumeId}/redo`, {});
      await refreshBundle();
      return "Redid the change.";
    });
  }

  async function reassess() {
    await perform(async () => {
      const res = await api.post(`/api/resumes/${resumeId}/scores/reassess`, {});
      setScores(res);
      setSuggestions(res.suggestions || []);
      await refreshBundle();
      return "Scores refreshed against the current resume and profile.";
    });
  }

  async function switchTemplate(template: string) {
    await perform(async () => {
      const res = await api.post(`/api/resumes/${resumeId}/template`, { template });
      setResume(res.resume);
      setScores(res.scores);
      await refreshBundle();
      return res.warning ? `${res.message} ${res.warning}` : res.message || "Template changed.";
    });
  }

  async function toggleSelection(ref: string, currentlyIncluded: boolean) {
    await perform(async () => {
      const sel = resume?.selection || { include: [], exclude: [] };
      const inc: string[] = Array.isArray(sel.include) ? sel.include : [];
      const exc: string[] = Array.isArray(sel.exclude) ? sel.exclude : [];
      let nextInclude = inc.filter((x) => x !== ref);
      let nextExclude = exc.filter((x) => x !== ref);
      if (currentlyIncluded) nextExclude.push(ref);
      else nextInclude.push(ref);
      const res = await api.post(`/api/resumes/${resumeId}/selection`, { include: nextInclude, exclude: nextExclude });
      await refreshBundle();
      return res.changed ? (currentlyIncluded ? "Removed from this resume." : "Added to this resume.") : "This item was already in that state.";
    });
  }

  async function applySuggestion(s: any) {
    await perform(async () => {
      await api.post(`/api/resumes/${resumeId}/scores/suggestions/${encodeURIComponent(s.id)}/apply`, {});
      await refreshBundle();
      return "Suggestion applied to this resume.";
    });
  }

  async function dismissSuggestion(s: any) {
    await perform(async () => {
      await api.post(`/api/resumes/${resumeId}/scores/suggestions/${encodeURIComponent(s.id)}/dismiss`, {});
      await refreshBundle();
      return "Suggestion dismissed.";
    });
  }

  async function answerRequirement(requirementId: string, text: string, saveToProfile: boolean): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.put(`/api/resumes/${resumeId}/answers`, { requirement_id: requirementId, answer: text, save_to_profile: saveToProfile });
      await refreshBundle();
      setNotice(
        saveToProfile
          ? "Answer saved to this resume and added to your profile as an achievement. Press Review to refresh Job Match."
          : "Answer saved for this resume only. It is not added to your profile. Press Review to refresh Job Match.",
      );
      return Boolean(res);
    } catch (e) {
      setError(errorMessage(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function regenerateSection(sectionId: string) {
    await perform(async () => {
      await api.post(`/api/resumes/${resumeId}/regenerate-section`, { section_id: sectionId });
      await refreshBundle();
      return "Section regenerated from your profile.";
    });
  }

  async function restoreVersion(versionId: string) {
    const ok = await confirmAction("Restore this version?", "The current content becomes a previous version, and the selected version's content is restored.");
    if (!ok) return;
    await perform(async () => {
      await api.post(`/api/resumes/${resumeId}/versions/${versionId}/restore`, {});
      await refreshBundle();
      return "Version restored. Scores may need a review.";
    });
  }

  async function saveRename() {
    const name = renameText.trim();
    if (!name) {
      setError("Enter a name for the resume.");
      return;
    }
    await perform(async () => {
      await api.patch(`/api/resumes/${resumeId}`, { display_name: name });
      setRenameOpen(false);
      await refreshBundle();
      return "Resume renamed.";
    });
  }

  async function duplicate() {
    await perform(async () => {
      const res = await api.post(`/api/resumes/${resumeId}/duplicate`, {});
      replace(router, `/resume/${res.resume.id}`);
      return null;
    });
  }

  async function regenerate() {
    const ok = await confirmAction("Regenerate this resume?", "This creates a new resume from your latest profile and the same job. The current resume is kept unchanged.");
    if (!ok) return;
    await perform(async () => {
      const res = await api.post(`/api/resumes/${resumeId}/regenerate`, {});
      replace(router, `/resume/${res.resume.id}`);
      return null;
    });
  }

  async function remove() {
    const ok = await confirmAction("Delete resume?", `"${resume?.display_name}" will be permanently deleted. This cannot be undone.`);
    if (!ok) return;
    await perform(async () => {
      await api.delete(`/api/resumes/${resumeId}`);
      replace(router, "/resumes");
      return null;
    });
  }

  async function exportResume(format: "pdf" | "docx", template: string | null): Promise<any | null> {
    if (busy) return null;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const payload: any = { format };
      if (template) payload.template = template;
      const res = await api.post(`/api/resumes/${resumeId}/export`, payload);
      const rec = res.export;
      setExports((prev) => [rec, ...prev.filter((e) => e.id !== rec.id)]);
      setNotice(`Export ready: ${rec.filename}`);
      return rec;
    } catch (e) {
      setError(errorMessage(e));
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function download(rec: any) {
    setError(null);
    try {
      const where = await downloadExportFile(rec);
      setNotice(`Downloaded ${rec.filename || rec.format} (${where}).`);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function sendChat(message: string): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await api.post(`/api/resumes/${resumeId}/chat`, { message });
      await refreshBundle();
      return true;
    } catch (e) {
      setError(errorMessage(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function decide(editIds: string[] | null, accept: boolean): Promise<boolean> {
    if (busy) return false;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.post(`/api/resumes/${resumeId}/chat/proposals/decide`, { edit_ids: editIds, accept });
      await refreshBundle();
      setNotice(res.applied ? "Chat suggestion applied and logged as a version." : res.rejected?.length ? "Chat suggestion dismissed." : "No pending suggestions were applied.");
      return true;
    } catch (e) {
      setError(errorMessage(e));
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <Screen>
        <Loading label="Loading resume…" />
      </Screen>
    );
  }

  if (!resume || !scores) {
    return (
      <Screen>
        <Row><Btn title="Back" variant="ghost" small onPress={() => back(router)} /></Row>
        <Banner tone="danger" text={error || "That resume was not found."} actionLabel="Back to resumes" onAction={() => replace(router, "/resumes")} />
      </Screen>
    );
  }

  const outdated = Boolean(scores.any_outdated);
  const tabs: { key: TabKey; label: string }[] = [
    { key: "overview", label: "Overview" },
    { key: "content", label: "Content" },
    { key: "edit", label: "Edit" },
    { key: "chat", label: pendingCount ? `Chat (${pendingCount})` : "Chat" },
  ];

  return (
    <Screen refreshing={refreshing} onRefresh={() => { setRefreshing(true); void loadAll(); }}>
      <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
        <Btn title="Back" variant="ghost" small onPress={() => back(router)} />
        <Muted>Revision {resume.revision}</Muted>
      </Row>

      <View style={{ gap: 6 }}>
        <Text style={styles.title}>{resume.display_name}</Text>
        <Row>
          <Chip label={kindLabel(resume.kind)} active={resume.kind === "tailored"} small />
          <Badge label={resume.template_info?.name || resume.template} />
          {resume.has_job && resume.job ? <Badge label={resume.job.title || "Job linked"} tone="primary" /> : null}
          {outdated ? <Badge label="Review outdated" tone="warning" /> : null}
        </Row>
        {resume.parent_id ? <Muted>Generated from another resume · parent {resume.parent_id}</Muted> : null}
        {resume.has_job && resume.job ? (
          <Muted>
            For {resume.job.title || "this job"}{resume.job.employer ? ` at ${resume.job.employer}` : ""} · {resume.job.requirement_count} requirements
          </Muted>
        ) : null}
      </View>

      <Row>
        <Btn title="Undo" variant="secondary" small disabled={busy || !resume.can_undo} onPress={() => void undo()} />
        <Btn title="Redo" variant="secondary" small disabled={busy || !resume.can_redo} onPress={() => void redo()} />
        <Btn title={outdated ? "Review again" : "Review scores"} variant={outdated ? "primary" : "secondary"} small loading={busy && outdated} disabled={busy} onPress={() => void reassess()} />
        <Btn title="Rename" variant="secondary" small disabled={busy} onPress={() => { setRenameText(resume.display_name); setRenameOpen(true); }} />
        <Btn title="Duplicate" variant="secondary" small disabled={busy} onPress={() => void duplicate()} />
        <Btn title="Regenerate" variant="secondary" small disabled={busy} onPress={() => void regenerate()} />
        <Btn title="Delete" variant="danger" small disabled={busy} onPress={() => void remove()} />
      </Row>

      {error ? <Banner tone="danger" text={error} /> : null}
      {notice ? <Banner tone="success" text={notice} /> : null}

      <Row>
        {tabs.map((t) => (
          <Chip key={t.key} label={t.label} active={tab === t.key} onPress={() => setTab(t.key)} />
        ))}
      </Row>

      {tab === "overview" ? (
        <OverviewTab
          resume={resume}
          scores={scores}
          suggestions={suggestions}
          templates={templates}
          versions={versions}
          exports={exports}
          busy={busy}
          onReassess={() => void reassess()}
          onApplySuggestion={(s: any) => void applySuggestion(s)}
          onDismissSuggestion={(s: any) => void dismissSuggestion(s)}
          onSwitchTemplate={(t: string) => void switchTemplate(t)}
          onAnswer={answerRequirement}
          onExport={exportResume}
          onDownload={(rec: any) => void download(rec)}
          onRestoreVersion={(vid: string) => void restoreVersion(vid)}
        />
      ) : null}

      {tab === "content" ? (
        <ContentTab
          resume={resume}
          profile={profile}
          busy={busy}
          onOps={(ops, description) => void applyOps(ops, description)}
          onRegenerateSection={(sid) => void regenerateSection(sid)}
          onToggleSelection={(ref, included) => void toggleSelection(ref, included)}
        />
      ) : null}

      {tab === "edit" ? (
        <EditTab
          resume={resume}
          busy={busy}
          onOps={(ops, description) => void applyOps(ops, description)}
          onRegenerateSection={(sid) => void regenerateSection(sid)}
        />
      ) : null}

      {tab === "chat" ? (
        <ChatTab
          resume={resume}
          busy={busy}
          pendingCount={pendingCount}
          onSend={sendChat}
          onDecide={decide}
        />
      ) : null}

      <ModalSheet
        visible={renameOpen}
        title="Rename resume"
        onClose={() => setRenameOpen(false)}
        footer={
          <Row wrap={false} style={{ justifyContent: "flex-end" }}>
            <Btn title="Cancel" variant="secondary" small onPress={() => setRenameOpen(false)} />
            <Btn title="Save name" small loading={busy} onPress={() => void saveRename()} />
          </Row>
        }
      >
        <Field label="Resume name" value={renameText} onChangeText={setRenameText} placeholder="Resume name" autoFocus />
      </ModalSheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  title: { fontSize: 23, fontWeight: "800", color: C.ink, letterSpacing: -0.3 },
});
