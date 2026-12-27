import { useFocusEffect } from "expo-router";
import { useCallback, useMemo, useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Badge, Banner, Btn, Card, Chip, Field, Heading, Loading, Muted, Row, Screen, Subtitle, Title } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { localId, linesToArray, tokensToArray } from "@/lib/format";
import { C, R, S } from "@/theme";

const PERSONAL: { key: string; label: string; placeholder?: string; multiline?: boolean }[] = [
  { key: "name", label: "Full name", placeholder: "Asha Rao" },
  { key: "headline", label: "Headline", placeholder: "Backend engineer · Python, Kafka" },
  { key: "email", label: "Email", placeholder: "you@example.com" },
  { key: "phone", label: "Phone", placeholder: "+91 98765 43210" },
  { key: "location", label: "Location", placeholder: "Bengaluru, India" },
  { key: "linkedin", label: "LinkedIn", placeholder: "https://www.linkedin.com/in/you" },
  { key: "github", label: "GitHub", placeholder: "https://github.com/you" },
  { key: "portfolio", label: "Portfolio", placeholder: "https://your.site" },
  { key: "website", label: "Website", placeholder: "https://your.site" },
  { key: "summary", label: "Professional summary", placeholder: "A short summary of your experience and strengths", multiline: true },
];

const VISIBILITY_FIELDS = ["email", "phone", "location", "linkedin", "github", "portfolio", "website"];

const EXPERIENCE_ARRAYS: { key: string; label: string; hint: string; tokens?: boolean }[] = [
  { key: "responsibilities", label: "Responsibilities", hint: "One per line" },
  { key: "contributions", label: "Contributions", hint: "One per line" },
  { key: "achievements", label: "Achievements", hint: "One per line" },
  { key: "business_impact", label: "Business impact", hint: "One per line" },
  { key: "tools", label: "Tools & technologies", hint: "Comma or newline separated", tokens: true },
];

const ADDITIONAL_LISTS: { key: string; label: string }[] = [
  { key: "languages", label: "Languages" },
  { key: "volunteering", label: "Volunteering" },
  { key: "publications", label: "Publications" },
  { key: "patents", label: "Patents" },
  { key: "extracurricular", label: "Extracurricular" },
  { key: "competitive_programming", label: "Competitive programming" },
  { key: "other", label: "Other" },
];

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value));
}

function LinesField({ label, value, onChange, hint, tokens }: { label: string; value: any; onChange: (arr: string[]) => void; hint?: string; tokens?: boolean }) {
  const arr = Array.isArray(value) ? value : [];
  return (
    <Field
      label={label}
      hint={hint}
      value={arr.join(tokens ? ", " : "\n")}
      onChangeText={(t) => onChange(tokens ? tokensToArray(t) : linesToArray(t))}
      placeholder={tokens ? "Python, Kafka, SQL" : "One item per line"}
      multiline
    />
  );
}

function SubCard({ children }: { children: any }) {
  return <View style={styles.subCard}>{children}</View>;
}

export default function ProfileScreen() {
  const [data, setData] = useState<any>(null);
  const [baseline, setBaseline] = useState("");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [starter, setStarter] = useState<any>(null);
  const [hasUsable, setHasUsable] = useState(false);
  const [revision, setRevision] = useState(0);
  const [starterTitle, setStarterTitle] = useState("");
  const [starterWhat, setStarterWhat] = useState("");
  const [starterHidden, setStarterHidden] = useState(false);

  const applyPayload = useCallback((res: any) => {
    const next = clone(res.profile);
    setData(next);
    setBaseline(JSON.stringify(next));
    setStarter(res.starter_example || null);
    setHasUsable(Boolean(res.has_usable_content));
    setRevision(res.revision ?? 0);
  }, []);

  const load = useCallback(async () => {
    try {
      const res = await api.get("/api/profile");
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

  const dirty = useMemo(() => Boolean(data) && JSON.stringify(data) !== baseline, [data, baseline]);

  function mutate(fn: (d: any) => void) {
    setData((prev: any) => {
      if (!prev) return prev;
      const next = clone(prev);
      fn(next);
      return next;
    });
    setNotice(null);
  }

  function setPersonal(key: string, value: string) {
    mutate((d) => {
      d.personal[key] = value;
    });
  }

  function addEntry(section: string, prefix: string, blank: any) {
    mutate((d) => {
      if (!d[section]) d[section] = [];
      d[section].push({ id: localId(prefix), ...blank });
    });
  }

  function updateEntry(section: string, index: number, patch: any) {
    mutate((d) => {
      d[section][index] = { ...d[section][index], ...patch };
    });
  }

  function removeEntry(section: string, index: number) {
    mutate((d) => {
      d[section].splice(index, 1);
    });
  }

  function addAdditional(list: string) {
    mutate((d) => {
      if (!d.additional) d.additional = {};
      if (!d.additional[list]) d.additional[list] = [];
      d.additional[list].push({ id: localId("add_"), name: "", description: "", date: "", issuer: "", url: "", proficiency: "" });
    });
  }

  function updateAdditional(list: string, index: number, patch: any) {
    mutate((d) => {
      d.additional[list][index] = { ...d.additional[list][index], ...patch };
    });
  }

  function removeAdditional(list: string, index: number) {
    mutate((d) => {
      d.additional[list].splice(index, 1);
    });
  }

  function useStarterAsProject() {
    const name = starterTitle.trim();
    const description = starterWhat.trim();
    if (!name && !description) {
      setError("Fill in what it was and what you did, or dismiss the example and add details yourself.");
      return;
    }
    setError(null);
    mutate((d) => {
      d.projects.push({ id: localId("prj_"), name: name || "Project", description, start_date: "", end_date: "", current: false, problem: "", contribution: "", challenges: "", solution: "", results: "", tools: [], link: "", organization: "", experience_id: null });
    });
    setStarterHidden(true);
    setNotice("Example added as a project below. Review it, then press Save profile.");
  }

  async function save() {
    if (!data) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.put("/api/profile", { data });
      applyPayload(res);
      setNotice(`Profile saved. Revision ${res.revision}.`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  function revert() {
    if (!baseline) return;
    setData(JSON.parse(baseline));
    setNotice("Unsaved changes reverted.");
    setError(null);
  }

  if (loading || !data) {
    return (
      <Screen>
        <Loading label="Loading profile…" />
      </Screen>
    );
  }

  const personal = data.personal || {};
  const visibility = data.contact_visibility || {};

  return (
    <Screen refreshing={refreshing} onRefresh={() => { setRefreshing(true); void load(); }}>
      <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <View style={{ flex: 1, gap: 2 }}>
          <Title>Profile</Title>
          <Subtitle>This profile is the single source of truth for every resume. Everything here is yours to edit.</Subtitle>
        </View>
        <Badge label={`Revision ${revision}`} />
      </Row>

      {error ? <Banner tone="danger" text={error} /> : null}
      {notice ? <Banner tone="success" text={notice} /> : null}
      {dirty ? <Banner tone="warning" text="You have unsaved profile changes." /> : null}

      <Card>
        <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
          <Heading>{dirty ? "Save your changes" : "Profile is up to date"}</Heading>
          <Badge label={hasUsable ? "Ready for resumes" : "Needs one real detail"} tone={hasUsable ? "success" : "warning"} />
        </Row>
        <Row>
          <Btn title="Save profile" onPress={() => void save()} loading={busy} disabled={busy || !dirty} />
          <Btn title="Revert" variant="secondary" onPress={revert} disabled={busy || !dirty} />
        </Row>
        <Muted>Manual edits only add to or update your profile. Uploaded details are kept unless you change them here.</Muted>
      </Card>

      {!hasUsable && starter && !starterHidden ? (
        <Card>
          <Badge label="Starter example" tone="primary" />
          <Heading>{starter.title}</Heading>
          <Muted>{starter.example}</Muted>
          <Muted>{starter.prompt}</Muted>
          <Field label={starter.fields?.[0]?.label || "What was it?"} value={starterTitle} onChangeText={setStarterTitle} placeholder={starter.fields?.[0]?.placeholder} />
          <Field label={starter.fields?.[1]?.label || "What did you do?"} value={starterWhat} onChangeText={setStarterWhat} placeholder={starter.fields?.[1]?.placeholder} multiline />
          <Row>
            <Btn title="Add as a project" onPress={useStarterAsProject} />
            <Btn title="I'll add my own details" variant="secondary" onPress={() => setStarterHidden(true)} />
          </Row>
          <Muted>This example is only a starting point. Replace it with something you actually did before saving.</Muted>
        </Card>
      ) : null}

      <Card>
        <Heading>Personal details</Heading>
        {PERSONAL.map((f) => (
          <Field
            key={f.key}
            label={f.label}
            value={personal[f.key] || ""}
            onChangeText={(t) => setPersonal(f.key, t)}
            placeholder={f.placeholder}
            multiline={f.multiline}
            autoCapitalize={f.key === "name" || f.key === "location" ? "words" : "sentences"}
            keyboardType={f.key === "email" ? "email-address" : f.key === "phone" ? "phone-pad" : "default"}
          />
        ))}
        <Muted>Contact visibility on resumes</Muted>
        <Row>
          {VISIBILITY_FIELDS.map((k) => (
            <Chip
              key={k}
              label={visibility[k] === false ? `${k} hidden` : `${k} shown`}
              tone={visibility[k] === false ? "default" : "success"}
              onPress={() =>
                mutate((d) => {
                  if (!d.contact_visibility) d.contact_visibility = {};
                  d.contact_visibility[k] = d.contact_visibility[k] === false;
                })
              }
            />
          ))}
        </Row>
      </Card>

      <Card>
        <Heading>Experience</Heading>
        {(data.experience || []).length === 0 ? <Muted>No experience entries yet. Add a role, internship or freelance engagement.</Muted> : null}
        {(data.experience || []).map((e: any, i: number) => (
          <SubCard key={e.id || i}>
            <Row wrap={false} style={{ justifyContent: "space-between" }}>
              <Text style={styles.subTitle}>{e.title || e.company || `Experience ${i + 1}`}</Text>
              <Btn title="Remove" variant="danger" small onPress={() => removeEntry("experience", i)} />
            </Row>
            <Field label="Job title" value={e.title || ""} onChangeText={(t) => updateEntry("experience", i, { title: t })} placeholder="Software Engineer" />
            <Field label="Company" value={e.company || ""} onChangeText={(t) => updateEntry("experience", i, { company: t })} placeholder="Acme Data" />
            <Field label="Employment type" value={e.employment_type || ""} onChangeText={(t) => updateEntry("experience", i, { employment_type: t })} placeholder="Full-time, Internship…" />
            <Field label="Location" value={e.location || ""} onChangeText={(t) => updateEntry("experience", i, { location: t })} placeholder="Bengaluru (Hybrid)" />
            <Row>
              <Field containerStyle={{ flex: 1, minWidth: 140 }} label="Start (YYYY-MM)" value={e.start_date || ""} onChangeText={(t) => updateEntry("experience", i, { start_date: t })} placeholder="2022-01" />
              <Field containerStyle={{ flex: 1, minWidth: 140 }} label="End (YYYY-MM)" value={e.end_date || ""} onChangeText={(t) => updateEntry("experience", i, { end_date: t })} placeholder="2024-06" editable={!e.current} />
            </Row>
            <Chip label={e.current ? "Current role: yes" : "Current role: no"} active={Boolean(e.current)} onPress={() => updateEntry("experience", i, { current: !e.current })} />
            {EXPERIENCE_ARRAYS.map((a) => (
              <LinesField key={a.key} label={a.label} hint={a.hint} value={e[a.key]} tokens={a.tokens} onChange={(arr) => updateEntry("experience", i, { [a.key]: arr })} />
            ))}
          </SubCard>
        ))}
        <Btn
          title="Add experience"
          variant="secondary"
          onPress={() => addEntry("experience", "exp_", { company: "", title: "", employment_type: "", location: "", start_date: "", end_date: "", current: false, responsibilities: [], contributions: [], achievements: [], business_impact: [], tools: [] })}
        />
      </Card>

      <Card>
        <Heading>Projects</Heading>
        {(data.projects || []).length === 0 ? <Muted>No projects yet. Projects are the strongest evidence for skills when you have limited work experience.</Muted> : null}
        {(data.projects || []).map((p: any, i: number) => (
          <SubCard key={p.id || i}>
            <Row wrap={false} style={{ justifyContent: "space-between" }}>
              <Text style={styles.subTitle}>{p.name || `Project ${i + 1}`}</Text>
              <Btn title="Remove" variant="danger" small onPress={() => removeEntry("projects", i)} />
            </Row>
            <Field label="Project name" value={p.name || ""} onChangeText={(t) => updateEntry("projects", i, { name: t })} placeholder="Kafka Streams Lab" />
            <Row>
              <Field containerStyle={{ flex: 1, minWidth: 140 }} label="Start (YYYY-MM)" value={p.start_date || ""} onChangeText={(t) => updateEntry("projects", i, { start_date: t })} placeholder="2024-02" />
              <Field containerStyle={{ flex: 1, minWidth: 140 }} label="End (YYYY-MM)" value={p.end_date || ""} onChangeText={(t) => updateEntry("projects", i, { end_date: t })} placeholder="2024-05" />
            </Row>
            <Field label="Description" value={p.description || ""} onChangeText={(t) => updateEntry("projects", i, { description: t })} multiline placeholder="What the project is and what it does" />
            <Field label="Problem" value={p.problem || ""} onChangeText={(t) => updateEntry("projects", i, { problem: t })} placeholder="What problem it addressed" />
            <Field label="Your contribution" value={p.contribution || ""} onChangeText={(t) => updateEntry("projects", i, { contribution: t })} placeholder="What you built or did" />
            <Field label="Challenges" value={p.challenges || ""} onChangeText={(t) => updateEntry("projects", i, { challenges: t })} placeholder="What was hard about it" />
            <Field label="Solution" value={p.solution || ""} onChangeText={(t) => updateEntry("projects", i, { solution: t })} placeholder="How you solved it" />
            <Field label="Results" value={p.results || ""} onChangeText={(t) => updateEntry("projects", i, { results: t })} placeholder="Outcome with numbers if you have them" />
            <LinesField label="Tools & technologies" hint="Comma separated" tokens value={p.tools} onChange={(arr) => updateEntry("projects", i, { tools: arr })} />
            <Field label="Link" value={p.link || ""} onChangeText={(t) => updateEntry("projects", i, { link: t })} placeholder="https://github.com/you/project" />
            <Field label="Organisation / course" value={p.organization || ""} onChangeText={(t) => updateEntry("projects", i, { organization: t })} placeholder="University course, employer, or self-directed" />
          </SubCard>
        ))}
        <Btn
          title="Add project"
          variant="secondary"
          onPress={() =>
            addEntry("projects", "prj_", { name: "", start_date: "", end_date: "", current: false, description: "", problem: "", contribution: "", challenges: "", solution: "", results: "", tools: [], link: "", organization: "", experience_id: null })
          }
        />
      </Card>

      <Card>
        <Heading>Education</Heading>
        {(data.education || []).length === 0 ? <Muted>No education entries yet.</Muted> : null}
        {(data.education || []).map((e: any, i: number) => (
          <SubCard key={e.id || i}>
            <Row wrap={false} style={{ justifyContent: "space-between" }}>
              <Text style={styles.subTitle}>{e.degree || e.institution || `Education ${i + 1}`}</Text>
              <Btn title="Remove" variant="danger" small onPress={() => removeEntry("education", i)} />
            </Row>
            <Field label="Institution" value={e.institution || ""} onChangeText={(t) => updateEntry("education", i, { institution: t })} placeholder="New University" />
            <Field label="Degree" value={e.degree || ""} onChangeText={(t) => updateEntry("education", i, { degree: t })} placeholder="B.Tech" />
            <Field label="Field of study" value={e.field || ""} onChangeText={(t) => updateEntry("education", i, { field: t })} placeholder="Computer Science" />
            <Row>
              <Field containerStyle={{ flex: 1, minWidth: 140 }} label="Start (YYYY-MM)" value={e.start_date || ""} onChangeText={(t) => updateEntry("education", i, { start_date: t })} placeholder="2018-08" />
              <Field containerStyle={{ flex: 1, minWidth: 140 }} label="End (YYYY-MM)" value={e.end_date || ""} onChangeText={(t) => updateEntry("education", i, { end_date: t })} placeholder="2022-05" />
            </Row>
            <Row>
              <Chip label={e.current ? "Currently studying" : "Completed"} active={Boolean(e.current)} onPress={() => updateEntry("education", i, { current: !e.current })} />
              <Chip label={e.expected ? "Expected" : "Awarded"} active={Boolean(e.expected)} onPress={() => updateEntry("education", i, { expected: !e.expected })} />
            </Row>
            <Field label="Grade / GPA" value={e.grade || ""} onChangeText={(t) => updateEntry("education", i, { grade: t })} placeholder="8.6 CGPA" />
            <Field label="Location" value={e.location || ""} onChangeText={(t) => updateEntry("education", i, { location: t })} placeholder="Bengaluru" />
            <LinesField label="Achievements" hint="One per line" value={e.achievements} onChange={(arr) => updateEntry("education", i, { achievements: arr })} />
          </SubCard>
        ))}
        <Btn
          title="Add education"
          variant="secondary"
          onPress={() => addEntry("education", "edu_", { institution: "", degree: "", field: "", start_date: "", end_date: "", current: false, expected: false, grade: "", location: "", achievements: [] })}
        />
      </Card>

      <Card>
        <Heading>Skills</Heading>
        {(data.skills || []).length === 0 ? <Muted>No skills yet. Only skills you can back up with experience or projects belong here.</Muted> : null}
        {(data.skills || []).map((s: any, i: number) => (
          <SubCard key={s.id || i}>
            <Row wrap={false} style={{ justifyContent: "space-between" }}>
              <Text style={styles.subTitle}>{s.name || `Skill ${i + 1}`}</Text>
              <Btn title="Remove" variant="danger" small onPress={() => removeEntry("skills", i)} />
            </Row>
            <Field label="Skill" value={s.name || ""} onChangeText={(t) => updateEntry("skills", i, { name: t })} placeholder="Python" autoCapitalize="words" />
            <Row>
              <Field containerStyle={{ flex: 1, minWidth: 140 }} label="Proficiency" value={s.proficiency || ""} onChangeText={(t) => updateEntry("skills", i, { proficiency: t })} placeholder="Advanced / Intermediate" />
              <Field
                containerStyle={{ flex: 1, minWidth: 140 }}
                label="Years of experience"
                value={s.years_experience === null || s.years_experience === undefined ? "" : String(s.years_experience)}
                onChangeText={(t) => {
                  const digits = t.replace(/[^0-9]/g, "");
                  updateEntry("skills", i, { years_experience: digits === "" ? null : Number(digits) });
                }}
                keyboardType="number-pad"
                placeholder="3"
              />
            </Row>
          </SubCard>
        ))}
        <Btn title="Add skill" variant="secondary" onPress={() => addEntry("skills", "skl_", { name: "", proficiency: "", years_experience: null, links: [] })} />
      </Card>

      <Card>
        <Heading>Certifications</Heading>
        {(data.certifications || []).length === 0 ? <Muted>No certifications yet.</Muted> : null}
        {(data.certifications || []).map((c: any, i: number) => (
          <SubCard key={c.id || i}>
            <Row wrap={false} style={{ justifyContent: "space-between" }}>
              <Text style={styles.subTitle}>{c.name || `Certification ${i + 1}`}</Text>
              <Btn title="Remove" variant="danger" small onPress={() => removeEntry("certifications", i)} />
            </Row>
            <Field label="Certification name" value={c.name || ""} onChangeText={(t) => updateEntry("certifications", i, { name: t })} placeholder="AWS Certified Cloud Practitioner" />
            <Field label="Issuer" value={c.issuer || ""} onChangeText={(t) => updateEntry("certifications", i, { issuer: t })} placeholder="Amazon Web Services" />
            <Row>
              <Field containerStyle={{ flex: 1, minWidth: 140 }} label="Issued (YYYY-MM)" value={c.issue_date || ""} onChangeText={(t) => updateEntry("certifications", i, { issue_date: t })} placeholder="2024-03" />
              <Field containerStyle={{ flex: 1, minWidth: 140 }} label="Expires (YYYY-MM)" value={c.expiration_date || ""} onChangeText={(t) => updateEntry("certifications", i, { expiration_date: t })} placeholder="2027-03" />
            </Row>
            <Field label="Credential URL" value={c.credential_url || ""} onChangeText={(t) => updateEntry("certifications", i, { credential_url: t })} placeholder="https://…" />
          </SubCard>
        ))}
        <Btn title="Add certification" variant="secondary" onPress={() => addEntry("certifications", "crt_", { name: "", issuer: "", issue_date: "", expiration_date: "", credential_url: "" })} />
      </Card>

      <Card>
        <Heading>Achievements</Heading>
        {(data.achievements || []).length === 0 ? <Muted>No achievements yet.</Muted> : null}
        {(data.achievements || []).map((a: any, i: number) => (
          <SubCard key={a.id || i}>
            <Row wrap={false} style={{ justifyContent: "space-between" }}>
              <Text style={styles.subTitle}>{a.name || `Achievement ${i + 1}`}</Text>
              <Btn title="Remove" variant="danger" small onPress={() => removeEntry("achievements", i)} />
            </Row>
            <Field label="Title" value={a.name || ""} onChangeText={(t) => updateEntry("achievements", i, { name: t })} placeholder="Hackathon winner" />
            <Field label="Description" value={a.description || ""} onChangeText={(t) => updateEntry("achievements", i, { description: t })} multiline placeholder="Won first place at a regional data engineering hackathon among 40 teams" />
            <Field label="Issuer / organisation" value={a.issuer || ""} onChangeText={(t) => updateEntry("achievements", i, { issuer: t })} placeholder="DataCon" />
            <Field label="Date (YYYY-MM)" value={a.date || ""} onChangeText={(t) => updateEntry("achievements", i, { date: t })} placeholder="2023-09" />
          </SubCard>
        ))}
        <Btn title="Add achievement" variant="secondary" onPress={() => addEntry("achievements", "ach_", { name: "", description: "", issuer: "", date: "", action: "", result: "", scale: "", time_period: "", measurement: "" })} />
      </Card>

      <Card>
        <Heading>Additional information</Heading>
        <Muted>Optional extras such as languages, volunteering, publications or patents.</Muted>
        {ADDITIONAL_LISTS.map((list) => {
          const items = data.additional?.[list.key] || [];
          return (
            <SubCard key={list.key}>
              <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
                <Text style={styles.subTitle}>{list.label}</Text>
                <Btn title="Add" variant="secondary" small onPress={() => addAdditional(list.key)} />
              </Row>
              {items.length === 0 ? <Muted>None added.</Muted> : null}
              {items.map((item: any, i: number) => (
                <View key={item.id || i} style={styles.addItem}>
                  <Field label="Name" value={item.name || ""} onChangeText={(t) => updateAdditional(list.key, i, { name: t })} placeholder={list.label === "Languages" ? "English" : "Title"} />
                  <Field label="Description" value={item.description || ""} onChangeText={(t) => updateAdditional(list.key, i, { description: t })} placeholder="Short detail" />
                  <Field label="Date" value={item.date || ""} onChangeText={(t) => updateAdditional(list.key, i, { date: t })} placeholder="YYYY-MM" />
                  <Btn title="Remove" variant="danger" small onPress={() => removeAdditional(list.key, i)} style={{ alignSelf: "flex-start" }} />
                </View>
              ))}
            </SubCard>
          );
        })}
      </Card>

      <Card>
        <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
          <Heading>Done editing?</Heading>
          <Btn title="Save profile" onPress={() => void save()} loading={busy} disabled={busy || !dirty} />
        </Row>
        <Muted>Saved changes are used the next time you generate or review a resume.</Muted>
      </Card>
    </Screen>
  );
}

const styles = StyleSheet.create({
  subCard: { borderWidth: 1, borderColor: C.border, borderRadius: R.md, padding: S.md, gap: S.sm, backgroundColor: C.surfaceAlt },
  subTitle: { fontSize: 14, fontWeight: "700", color: C.ink, flex: 1 },
  addItem: { borderTopWidth: 1, borderTopColor: C.border, paddingTop: S.sm, gap: S.xs, marginTop: S.xs },
});
