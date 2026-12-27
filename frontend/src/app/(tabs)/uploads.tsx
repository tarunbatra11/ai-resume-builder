import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Badge, Banner, Btn, Card, Chip, EmptyState, Heading, Loading, ModalSheet, Muted, Row, Screen, Subtitle, Title } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { pickResumeFiles, uploadResumeFiles } from "@/lib/files";
import { confirmAction, fmtBytes, fmtDate, go } from "@/lib/format";
import { C, S } from "@/theme";

function statusTone(status: string): "success" | "warning" | "danger" | "primary" | "default" {
  if (status === "complete") return "success";
  if (status === "partial") return "warning";
  if (status === "failed") return "danger";
  if (status === "queued" || status === "processing") return "primary";
  return "default";
}

function statusLabel(u: any): string {
  if (u.status === "complete") return "Imported";
  if (u.status === "partial") return "Partly imported";
  if (u.status === "failed") return "Could not read";
  if (u.status === "processing") return `Processing ${u.progress ?? 0}%`;
  if (u.status === "queued") return "Queued";
  return u.status || "Unknown";
}

export default function UploadsScreen() {
  const router = useRouter();
  const [uploads, setUploads] = useState<any[]>([]);
  const [stats, setStats] = useState<any>({});
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [busyLabel, setBusyLabel] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [textModal, setTextModal] = useState<{ filename: string; text: string } | null>(null);

  const applyPayload = useCallback((res: any) => {
    setUploads(res.uploads || []);
    setStats(res.import_status || {});
    setRevision(res.profile_revision ?? 0);
  }, []);

  const load = useCallback(async () => {
    try {
      const res = await api.get("/api/uploads");
      applyPayload(res);
      setError(null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [applyPayload]);

  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );

  async function pollUntilSettled(): Promise<void> {
    for (let i = 0; i < 25; i += 1) {
      const res = await api.get("/api/uploads");
      applyPayload(res);
      const pending = (res.uploads || []).some((u: any) => u.is_processing);
      if (!pending) return;
      await new Promise((resolve) => setTimeout(resolve, 1200));
    }
  }

  async function chooseAndUpload() {
    setError(null);
    setNotice(null);
    let files: any[] = [];
    try {
      files = await pickResumeFiles();
    } catch (e) {
      setError(errorMessage(e));
      return;
    }
    if (files.length === 0) return;
    setBusy(true);
    setBusyLabel(`Uploading ${files.length} file${files.length === 1 ? "" : "s"}…`);
    try {
      const res = await uploadResumeFiles(files);
      applyPayload(res);
      await pollUntilSettled();
      setNotice(
        `${files.length} file${files.length === 1 ? "" : "s"} uploaded. Newer uploads take priority, arrays are combined, and blanks never erase your profile.`,
      );
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
      setBusyLabel(null);
    }
  }

  async function retry(u: any) {
    setError(null);
    setNotice(null);
    setBusy(true);
    setBusyLabel("Retrying import…");
    try {
      const res = await api.post(`/api/uploads/${u.id}/retry`, {});
      applyPayload(res);
      await pollUntilSettled();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
      setBusyLabel(null);
    }
  }

  async function viewText(u: any) {
    setError(null);
    try {
      const res = await api.get(`/api/uploads/${u.id}?include_text=true`);
      setTextModal({ filename: res.upload?.original_filename || u.original_filename, text: res.upload?.extracted_text || "(No text was extracted from this file.)" });
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  async function copyDraft(u: any) {
    setError(null);
    setBusy(true);
    setBusyLabel("Preparing draft…");
    try {
      const res = await api.post(`/api/uploads/${u.id}/copy`, {});
      go(router, `/resume/${res.resume.id}`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
      setBusyLabel(null);
    }
  }

  async function remove(u: any) {
    const ok = await confirmAction("Delete uploaded file?", `"${u.original_filename}" will be removed from your uploads. Your career profile and generated resumes are not changed.`);
    if (!ok) return;
    setError(null);
    setBusy(true);
    try {
      const res = await api.delete(`/api/uploads/${u.id}`);
      applyPayload(res);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen refreshing={refreshing} onRefresh={() => { setRefreshing(true); void load(); }}>
      <Title>Uploads</Title>
      <Subtitle>Upload one or more PDF or DOCX resumes. Newer uploads take priority and every detail is combined into your career profile.</Subtitle>

      {error ? <Banner tone="danger" text={error} /> : null}
      {notice ? <Banner tone="success" text={notice} /> : null}

      <Card>
        <Heading>Add resumes</Heading>
        <Muted>
          PDF and DOCX only. Dates, company names and details are read from each file. Blank fields never erase what is already in your profile.
        </Muted>
        <Row>
          <Btn title={busy ? busyLabel || "Working…" : "Choose PDF or DOCX files"} onPress={() => void chooseAndUpload()} loading={busy} disabled={busy} />
          <Btn title="View profile" variant="secondary" onPress={() => go(router, "/profile")} />
        </Row>
        <Row>
          <Chip label={`Profile revision ${revision}`} />
          <Chip label={`${stats.experience ?? 0} experience`} />
          <Chip label={`${stats.projects ?? 0} projects`} />
          <Chip label={`${stats.education ?? 0} education`} />
          <Chip label={`${stats.skills ?? 0} skills`} />
          <Chip label={`${stats.certifications ?? 0} certifications`} />
        </Row>
      </Card>

      {loading ? (
        <Loading label="Loading uploads…" />
      ) : uploads.length === 0 ? (
        <EmptyState title="No uploads yet" text="Upload your current resume to build your career profile, or enter details manually in Profile." />
      ) : (
        uploads.map((u: any) => (
          <Card key={u.id}>
            <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
              <Text style={styles.name} numberOfLines={2}>{u.original_filename || u.display_name}</Text>
              <Badge label={statusLabel(u)} tone={statusTone(u.status)} />
            </Row>
            <Muted>
              Upload #{u.upload_order} · {u.format?.toUpperCase()} · {fmtBytes(u.size_bytes)} · {fmtDate(u.uploaded_at, true)}
            </Muted>
            {u.error ? <Banner tone="danger" text={u.error} /> : null}
            {u.status === "partial" && u.skipped_sections?.length ? (
              <Banner tone="warning" text={`Skipped: ${u.skipped_sections.join(", ")}. The rest of the resume was imported.`} />
            ) : null}
            {u.import_summary && Object.keys(u.import_summary).length > 0 ? (
              <Row>
                {Object.entries(u.import_summary)
                  .filter(([, v]) => typeof v === "number" && v > 0)
                  .slice(0, 8)
                  .map(([k, v]) => (
                    <Chip key={k} small label={`${String(k).replace(/_/g, " ")}: ${v}`} />
                  ))}
              </Row>
            ) : null}
            {u.skipped_sections?.length && u.status !== "partial" ? (
              <Muted>Skipped sections: {u.skipped_sections.join(", ")}</Muted>
            ) : null}
            <Row>
              {u.is_readable ? <Btn title="Copy draft" small disabled={busy} onPress={() => void copyDraft(u)} /> : null}
              {u.is_readable ? <Btn title="View text" variant="secondary" small onPress={() => void viewText(u)} /> : null}
              {u.status === "failed" || u.status === "partial" ? (
                <Btn title="Retry" variant="secondary" small disabled={busy} onPress={() => void retry(u)} />
              ) : null}
              <Btn title="Delete" variant="danger" small disabled={busy} onPress={() => void remove(u)} />
            </Row>
          </Card>
        ))
      )}

      <ModalSheet visible={Boolean(textModal)} title={textModal ? `Extracted text — ${textModal.filename}` : "Extracted text"} onClose={() => setTextModal(null)}>
        <Text selectable style={styles.extracted}>{textModal?.text}</Text>
      </ModalSheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  name: { fontSize: 16, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
  extracted: { fontSize: 12, lineHeight: 18, color: C.inkSoft, fontFamily: "monospace" },
});
