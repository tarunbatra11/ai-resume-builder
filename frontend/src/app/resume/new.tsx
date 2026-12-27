import { useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Badge, Banner, Btn, Card, Chip, Field, Heading, Loading, Muted, Row, Screen, Subtitle, Title } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { back, go, replace } from "@/lib/format";
import { C, S } from "@/theme";

export default function NewResumeScreen() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [templates, setTemplates] = useState<any[]>([]);
  const [jobs, setJobs] = useState<any[]>([]);
  const [hasUsable, setHasUsable] = useState(true);
  const [kind, setKind] = useState<"general" | "tailored">("general");
  const [template, setTemplate] = useState("classic");
  const [displayName, setDisplayName] = useState("");
  const [jobMode, setJobMode] = useState<"existing" | "paste">("existing");
  const [selectedJobId, setSelectedJobId] = useState<number | null>(null);
  const [jobText, setJobText] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [employer, setEmployer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [profileEmpty, setProfileEmpty] = useState(false);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [t, j, p, s] = await Promise.all([api.get("/api/templates"), api.get("/api/jobs"), api.get("/api/profile"), api.get("/api/settings")]);
        if (!alive) return;
        const tpls = t.templates || [];
        setTemplates(tpls);
        const list = j.jobs || [];
        setJobs(list);
        if (list.length) setSelectedJobId(list[0].id);
        setHasUsable(Boolean(p.has_usable_content));
        const pref = s?.preferences?.default_template;
        const fallback = t.default || "classic";
        setTemplate(pref && tpls.some((x: any) => x.id === pref) ? pref : fallback);
      } catch (e) {
        if (alive) setError(errorMessage(e));
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  async function create() {
    setError(null);
    setProfileEmpty(false);
    if (kind === "tailored") {
      if (jobMode === "existing" && !selectedJobId) {
        setError("Choose a saved job posting, or switch to pasting a new one.");
        return;
      }
      if (jobMode === "paste" && !jobText.trim()) {
        setError("Paste the job description to tailor your resume.");
        return;
      }
    }
    setBusy(true);
    try {
      const payload: any = { kind, template };
      if (displayName.trim()) payload.display_name = displayName.trim();
      if (kind === "tailored") {
        if (jobMode === "existing") {
          payload.job_id = selectedJobId;
        } else {
          payload.job_text = jobText.trim();
          if (jobTitle.trim()) payload.job_title = jobTitle.trim();
          if (employer.trim()) payload.employer = employer.trim();
        }
      }
      const res = await api.post("/api/resumes", payload);
      replace(router, `/resume/${res.resume.id}`);
    } catch (e: any) {
      if (e && e.code === "profile_empty") setProfileEmpty(true);
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const selectedTemplate = templates.find((t) => t.id === template);

  return (
    <Screen>
      <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
        <Btn title="Back" variant="ghost" small onPress={() => back(router)} />
      </Row>
      <Title>New resume</Title>
      <Subtitle>Generate a general resume or tailor one to a specific job posting. Every line comes from your profile.</Subtitle>

      {error ? (
        <Banner tone="danger" text={error}>
          {profileEmpty ? (
            <Row>
              <Btn title="Open profile" variant="secondary" small onPress={() => go(router, "/profile")} />
              <Btn title="Upload a resume" variant="secondary" small onPress={() => go(router, "/uploads")} />
            </Row>
          ) : null}
        </Banner>
      ) : null}
      {!hasUsable && !loading ? (
        <Banner
          tone="warning"
          text="Your profile has no experience, projects, education or skills yet. Add one real detail or upload a resume before generating."
        />
      ) : null}

      {loading ? (
        <Loading label="Loading options…" />
      ) : (
        <>
          <Card>
            <Heading>What kind of resume?</Heading>
            <Row>
              <Chip label="General resume" active={kind === "general"} onPress={() => setKind("general")} />
              <Chip label="Tailored to a job" active={kind === "tailored"} onPress={() => setKind("tailored")} />
            </Row>
            <Muted>
              {kind === "general"
                ? "A general resume presents your strongest experience and projects without targeting a specific posting."
                : "A tailored resume focuses your experience, projects and skills on the job’s requirements and shows Job Match with gap questions."}
            </Muted>
          </Card>

          {kind === "tailored" ? (
            <Card>
              <Heading>Job posting</Heading>
              <Row>
                <Chip label="Use a saved job" active={jobMode === "existing"} onPress={() => setJobMode("existing")} />
                <Chip label="Paste a new job" active={jobMode === "paste"} onPress={() => setJobMode("paste")} />
              </Row>
              {jobMode === "existing" ? (
                jobs.length === 0 ? (
                  <View style={{ gap: S.sm }}>
                    <Muted>No saved job postings yet.</Muted>
                    <Btn title="Add a job posting" variant="secondary" small onPress={() => go(router, "/job/new")} />
                  </View>
                ) : (
                  jobs.map((j: any) => (
                    <View key={j.id} style={[styles.jobOption, selectedJobId === j.id && styles.jobOptionActive]}>
                      <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                        <Text style={styles.jobName} numberOfLines={2}>{j.title || "Untitled job"}</Text>
                        <Chip label={selectedJobId === j.id ? "Selected" : "Choose"} active={selectedJobId === j.id} small onPress={() => setSelectedJobId(j.id)} />
                      </Row>
                      <Muted>{j.employer || "Employer not set"} · {j.required_count} required · {j.preferred_count} preferred</Muted>
                      {j.failed ? <Badge label="Needs pasted text — open it to fix" tone="warning" /> : null}
                    </View>
                  ))
                )
              ) : (
                <>
                  <Field label="Job description" value={jobText} onChangeText={setJobText} placeholder="Paste the full job description, including requirements" multiline style={{ minHeight: 200 }} />
                  <Field label="Job title (optional)" value={jobTitle} onChangeText={setJobTitle} placeholder="Backend Engineer" />
                  <Field label="Employer (optional)" value={employer} onChangeText={setEmployer} placeholder="Acme Corp" />
                </>
              )}
            </Card>
          ) : null}

          <Card>
            <Heading>Template</Heading>
            <Row>
              {templates.map((t: any) => (
                <Chip key={t.id} label={t.ats_friendly === false ? `${t.name} (not ATS)` : t.name} active={template === t.id} onPress={() => setTemplate(t.id)} />
              ))}
            </Row>
            {selectedTemplate ? (
              <Muted>
                {selectedTemplate.description}
                {selectedTemplate.ats_friendly === false ? " This template trades some ATS-friendliness for a bolder look." : ""}
              </Muted>
            ) : null}
            <Muted>You can switch templates later without changing any text.</Muted>
          </Card>

          <Card>
            <Heading>Name (optional)</Heading>
            <Field value={displayName} onChangeText={setDisplayName} placeholder="Leave blank for a name based on your profile and job" hint="You can rename the resume at any time." />
            <Btn title={kind === "tailored" ? "Generate tailored resume" : "Generate general resume"} onPress={() => void create()} loading={busy} disabled={busy} />
          </Card>
        </>
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  jobOption: { borderWidth: 1, borderColor: C.border, borderRadius: 12, padding: S.md, gap: 4, backgroundColor: C.surfaceAlt },
  jobOptionActive: { borderColor: C.primary, backgroundColor: C.primarySoft },
  jobName: { fontSize: 14, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
});
