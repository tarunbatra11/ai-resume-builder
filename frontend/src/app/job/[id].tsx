import { useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useMemo, useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Badge, Banner, Btn, Card, Chip, Field, Heading, Loading, Muted, Row, Screen, Subtitle, Title } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { back, go, replace, tokensToArray } from "@/lib/format";
import { C, R, S } from "@/theme";

type DraftReq = any;

function reqText(r: DraftReq): string {
  return r.text || r.display || "";
}

function reqSkills(r: DraftReq): string {
  const all = [...(r.all_of || []), ...(r.any_of || [])];
  return Array.isArray(all) ? all.join(", ") : "";
}

export default function JobDetailScreen() {
  const params = useLocalSearchParams<{ id?: string }>();
  const jobId = String(params.id || "");
  const router = useRouter();
  const [job, setJob] = useState<any>(null);
  const [draft, setDraft] = useState<DraftReq[]>([]);
  const [baseline, setBaseline] = useState("[]");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [profileEmpty, setProfileEmpty] = useState(false);
  const [newText, setNewText] = useState("");
  const [newPriority, setNewPriority] = useState<"required" | "preferred">("required");
  const [newSkills, setNewSkills] = useState("");
  const [editTitle, setEditTitle] = useState("");
  const [editEmployer, setEditEmployer] = useState("");
  const [editText, setEditText] = useState("");
  const [showReanalyze, setShowReanalyze] = useState(false);

  const applyJob = useCallback((j: any) => {
    setJob(j);
    const reqs = JSON.parse(JSON.stringify(j.requirements || []));
    setDraft(reqs);
    setBaseline(JSON.stringify(reqs));
    setEditTitle(j.title || "");
    setEditEmployer(j.employer || "");
    setEditText(j.raw_text || "");
  }, []);

  const load = useCallback(async () => {
    try {
      const res = await api.get(`/api/jobs/${jobId}`);
      applyJob(res.job);
      setError(null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [jobId, applyJob]);

  useEffect(() => {
    void load();
  }, [load]);

  const dirty = useMemo(() => JSON.stringify(draft) !== baseline, [draft, baseline]);

  function updateReq(index: number, patch: any) {
    setDraft((prev) => prev.map((r, i) => (i === index ? { ...r, ...patch } : r)));
    setNotice(null);
  }

  function changeText(index: number, value: string) {
    setDraft((prev) =>
      prev.map((r, i) => {
        if (i !== index) return r;
        const next = { ...r, text: value, display: value, user_edited: true };
        delete next.any_of;
        delete next.all_of;
        delete next.terms;
        return next;
      }),
    );
    setNotice(null);
  }

  function changeSkills(index: number, value: string) {
    const list = tokensToArray(value);
    setDraft((prev) =>
      prev.map((r, i) => {
        if (i !== index) return r;
        const next = { ...r, any_of: list, all_of: [], user_edited: true };
        delete next.terms;
        return next;
      }),
    );
    setNotice(null);
  }

  function addRequirement() {
    const text = newText.trim();
    if (!text) {
      setError("Describe the requirement to add.");
      return;
    }
    setError(null);
    const skills = tokensToArray(newSkills);
    const req: DraftReq = {
      id: `req_local_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`,
      text,
      display: text,
      priority: newPriority,
      category: "skill",
      any_of: skills,
      all_of: [],
      user_edited: true,
      excluded: false,
    };
    setDraft((prev) => [...prev, req]);
    setNewText("");
    setNewSkills("");
    setNewPriority("required");
    setNotice("Requirement added locally. Press Save requirements to keep it.");
  }

  async function saveRequirements() {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.put(`/api/jobs/${jobId}/requirements`, { requirements: draft });
      applyJob(res.job);
      const n = res.resumes_updated || 0;
      setNotice(`Requirements saved.${n ? ` ${n} linked resume${n === 1 ? "" : "s"} will ask for a score review.` : ""}`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function reanalyze() {
    if (!editText.trim()) {
      setError("Paste the job description text before re-analyzing.");
      return;
    }
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.post("/api/jobs/analyze", {
        job_id: job.id,
        text: editText.trim(),
        title: editTitle.trim(),
        employer: editEmployer.trim(),
      });
      applyJob(res.job);
      setShowReanalyze(false);
      setNotice(`Job posting re-analyzed. ${res.job.requirement_count} requirements found.`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function tailorResume() {
    setBusy(true);
    setError(null);
    setProfileEmpty(false);
    setNotice(null);
    try {
      const res = await api.post("/api/resumes", { kind: "tailored", job_id: job.id });
      replace(router, `/resume/${res.resume.id}`);
    } catch (e: any) {
      if (e && e.code === "profile_empty") setProfileEmpty(true);
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <Screen>
        <Loading label="Loading job posting…" />
      </Screen>
    );
  }

  if (!job) {
    return (
      <Screen>
        <Row><Btn title="Back" variant="ghost" small onPress={() => (router.canGoBack() ? router.back() : replace(router, "/jobs"))} /></Row>
        <Banner tone="danger" text={error || "That job posting was not found."} />
      </Screen>
    );
  }

  const statusLabel = job.fetch_status === "fetch_failed" ? "Fetch failed" : job.fetch_status === "fetched" ? "Fetched from URL" : "Pasted text";

  return (
    <Screen>
      <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
        <Btn title="Back" variant="ghost" small onPress={() => back(router)} />
        <Badge label={statusLabel} tone={job.fetch_status === "fetch_failed" ? "warning" : "default"} />
      </Row>
      <Title>{job.title || "Job posting"}</Title>
      <Subtitle>{job.employer || "Employer not specified"}{job.source_url ? ` · ${job.source_url}` : ""}</Subtitle>

      {error ? (
        <Banner tone="danger" text={error}>
          {profileEmpty ? <Btn title="Open profile" variant="secondary" small onPress={() => go(router, "/profile")} /> : null}
        </Banner>
      ) : null}
      {notice ? <Banner tone="success" text={notice} /> : null}
      {job.fetch_status === "fetch_failed" ? (
        <Banner
          tone="warning"
          text={`${job.fetch_error || "The job page could not be fetched."} Open “Paste the description instead” below, paste the text and re-analyze.`}
          actionLabel={showReanalyze ? "Hide paste box" : "Paste the description instead"}
          onAction={() => setShowReanalyze((v) => !v)}
        />
      ) : null}

      <Card>
        <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
          <Heading>Requirements</Heading>
          <Row>
            <Badge label={`${job.required_count} required`} tone="primary" />
            <Badge label={`${job.preferred_count} preferred`} />
          </Row>
        </Row>
        <Muted>Edit the wording, switch priority, or ignore a requirement. Changes apply to resumes you tailor to this job.</Muted>
        {draft.length === 0 ? <Muted>No requirements yet. Add one below, or paste the full job text to analyze it automatically.</Muted> : null}
        {draft.map((r, i) => (
          <View key={r.id || i} style={[styles.reqCard, r.excluded && { opacity: 0.6 }]}>
            <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
              <Text style={styles.reqTitle} numberOfLines={2}>{r.display || r.text || `Requirement ${i + 1}`}</Text>
              <Btn title="Remove" variant="danger" small onPress={() => setDraft((prev) => prev.filter((_, idx) => idx !== i))} />
            </Row>
            <Field label="Requirement text" value={reqText(r)} onChangeText={(t) => changeText(i, t)} placeholder="Experience with Python" />
            <Field label="Skills that satisfy it (comma separated)" value={reqSkills(r)} onChangeText={(t) => changeSkills(i, t)} placeholder="python" hint="Leave blank and edit the wording to re-detect automatically." />
            <Row>
              <Chip label="Required" active={r.priority !== "preferred"} onPress={() => updateReq(i, { priority: "required", weight: 2, user_edited: true })} />
              <Chip label="Preferred" active={r.priority === "preferred"} onPress={() => updateReq(i, { priority: "preferred", weight: 1, user_edited: true })} />
              <Chip
                label={r.excluded ? "Ignored (tap to restore)" : "Ignore requirement"}
                tone={r.excluded ? "warning" : "default"}
                onPress={() => updateReq(i, { excluded: !r.excluded, user_edited: true })}
              />
            </Row>
          </View>
        ))}
        {dirty ? <Banner tone="warning" text="You have unsaved requirement changes." /> : null}
        <Row>
          <Btn title="Save requirements" onPress={() => void saveRequirements()} loading={busy} disabled={busy || !dirty} />
          <Btn title="Revert" variant="secondary" onPress={() => setDraft(JSON.parse(baseline))} disabled={busy || !dirty} />
        </Row>
      </Card>

      <Card>
        <Heading>Add a requirement</Heading>
        <Field label="What is required?" value={newText} onChangeText={setNewText} placeholder="Experience with Kubernetes" />
        <Field label="Skills that satisfy it (optional)" value={newSkills} onChangeText={setNewSkills} placeholder="kubernetes, k8s" hint="Comma separated. If left blank, skills are detected from the text you type above." />
        <Row>
          <Chip label="Required" active={newPriority === "required"} onPress={() => setNewPriority("required")} />
          <Chip label="Preferred" active={newPriority === "preferred"} onPress={() => setNewPriority("preferred")} />
        </Row>
        <Btn title="Add requirement" variant="secondary" onPress={addRequirement} />
      </Card>

      <Card>
        <Heading>Tailor a resume to this job</Heading>
        <Muted>Generate a resume using this job’s requirements. Unsaved requirement changes are not included until you save them.</Muted>
        <Btn title="Tailor a resume" onPress={() => void tailorResume()} loading={busy} disabled={busy || dirty} />
      </Card>

      <Card>
        <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
          <Heading>Job posting text</Heading>
          <Btn title={showReanalyze ? "Close editor" : "Edit & re-analyze"} variant="secondary" small onPress={() => setShowReanalyze((v) => !v)} />
        </Row>
        {!showReanalyze ? (
          <Muted>{job.raw_text ? `${job.raw_text.length} characters saved. Re-analysis replaces the requirement list with a fresh extraction.` : "No job text saved yet. Paste the description to analyze it."}</Muted>
        ) : (
          <>
            <Field label="Job title" value={editTitle} onChangeText={setEditTitle} placeholder="Backend Engineer" />
            <Field label="Employer" value={editEmployer} onChangeText={setEditEmployer} placeholder="Acme Corp" />
            <Field label="Job description text" value={editText} onChangeText={setEditText} multiline style={{ minHeight: 200 }} placeholder="Paste the full job description" />
            <Btn title="Re-analyze posting" onPress={() => void reanalyze()} loading={busy} />
            <Muted>Re-analyzing replaces your requirement edits with a fresh analysis of this text.</Muted>
          </>
        )}
      </Card>
    </Screen>
  );
}

const styles = StyleSheet.create({
  reqCard: { borderWidth: 1, borderColor: C.border, borderRadius: R.md, padding: S.md, gap: S.sm, backgroundColor: C.surfaceAlt },
  reqTitle: { fontSize: 14, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
});
