import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { Badge, Banner, Btn, Card, Chip, Heading, Loading, Muted, Row, Screen, Subtitle, Title } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { fmtDate, go, kindLabel, scoreTone } from "@/lib/format";
import { C, S } from "@/theme";

export default function HomeScreen() {
  const { user } = useAuth();
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [profile, setProfile] = useState<any>(null);
  const [resumes, setResumes] = useState<any>(null);
  const [uploads, setUploads] = useState<any>(null);
  const [jobs, setJobs] = useState<any>(null);
  const [settings, setSettings] = useState<any>(null);

  const load = useCallback(async () => {
    try {
      const [p, r, u, j, s] = await Promise.all([
        api.get("/api/profile"),
        api.get("/api/resumes"),
        api.get("/api/uploads"),
        api.get("/api/jobs"),
        api.get("/api/settings"),
      ]);
      setProfile(p);
      setResumes(r);
      setUploads(u);
      setJobs(j);
      setSettings(s);
      setError(null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );

  if (loading) {
    return (
      <Screen>
        <Loading label="Loading your workspace…" />
      </Screen>
    );
  }

  const stats = profile?.stats || {};
  const usable = Boolean(profile?.has_usable_content);
  const counts = resumes?.counts || {};
  const recent = (resumes?.resumes || []).slice(0, 3);
  const recentJobs = (jobs?.jobs || []).slice(0, 3);
  const firstName = (user?.name || "").split(" ")[0] || "there";

  return (
    <Screen refreshing={refreshing} onRefresh={() => { setRefreshing(true); void load(); }}>
      <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <View style={{ flex: 1, gap: 2, paddingRight: S.sm }}>
          <Title>Hi, {firstName}</Title>
          <Subtitle>Your career profile powers every resume you generate.</Subtitle>
        </View>
        <Btn title="Settings" variant="secondary" small onPress={() => go(router, "/settings")} />
      </Row>

      {error ? <Banner tone="danger" text={error} actionLabel="Try again" onAction={() => void load()} /> : null}

      <Card>
        <Heading>Start something</Heading>
        <View style={styles.grid}>
          <Btn title="Upload a resume" onPress={() => go(router, "/uploads")} style={styles.gridBtn} />
          <Btn title="Edit profile" variant="secondary" onPress={() => go(router, "/profile")} style={styles.gridBtn} />
          <Btn title="General resume" variant="secondary" onPress={() => go(router, "/resume/new")} style={styles.gridBtn} />
          <Btn title="Tailor to a job" variant="secondary" onPress={() => go(router, "/resumes")} style={styles.gridBtn} />
        </View>
        <Muted>Every generated resume is built only from what is in your profile — nothing is invented.</Muted>
      </Card>

      <Card>
        <Row wrap={false} style={{ justifyContent: "space-between" }}>
          <Heading>Career profile</Heading>
          <Badge label={`Revision ${profile?.revision ?? 0}`} />
        </Row>
        {!usable ? (
          <Banner
            tone="warning"
            text="Your profile has no experience, projects, education or skills yet. Upload a resume or add one real detail to get started."
            actionLabel="Open profile"
            onAction={() => go(router, "/profile")}
          />
        ) : null}
        <Row>
          <Chip label={`${stats.experience ?? 0} experience`} tone={(stats.experience ?? 0) > 0 ? "success" : "default"} />
          <Chip label={`${stats.projects ?? 0} projects`} tone={(stats.projects ?? 0) > 0 ? "success" : "default"} />
          <Chip label={`${stats.education ?? 0} education`} tone={(stats.education ?? 0) > 0 ? "success" : "default"} />
          <Chip label={`${stats.skills ?? 0} skills`} tone={(stats.skills ?? 0) > 0 ? "success" : "default"} />
          <Chip label={`${stats.certifications ?? 0} certifications`} />
          <Chip label={`${stats.achievements ?? 0} achievements`} />
        </Row>
        <Row>
          <Btn title="Open profile" variant="secondary" small onPress={() => go(router, "/profile")} />
          <Btn title="Import resumes" variant="ghost" small onPress={() => go(router, "/uploads")} />
        </Row>
      </Card>

      <Card>
        <Row wrap={false} style={{ justifyContent: "space-between" }}>
          <Heading>Your resumes</Heading>
          <Btn title="View all" variant="ghost" small onPress={() => go(router, "/resumes")} />
        </Row>
        <Muted>
          {counts.all ?? 0} generated · {counts.uploads ?? 0} uploaded originals · {counts.general ?? 0} general · {counts.tailored ?? 0} tailored · {counts.regenerated ?? 0} regenerated
        </Muted>
        {recent.length === 0 ? (
          <Muted>No resumes generated yet. Build a general resume or tailor one to a job posting.</Muted>
        ) : (
          recent.map((r: any) => (
            <Pressable key={r.id} onPress={() => go(router, `/resume/${r.id}`)} style={({ pressed }) => [styles.item, pressed && { opacity: 0.7 }]}>
              <View style={{ flex: 1, gap: 3 }}>
                <Text style={styles.itemTitle} numberOfLines={1}>{r.display_name}</Text>
                <Muted>{kindLabel(r.kind)} · updated {fmtDate(r.updated_at)}</Muted>
              </View>
              <View style={{ alignItems: "flex-end", gap: 4 }}>
                <Badge label={`Quality ${r.scores?.quality?.score ?? "—"}`} tone={scoreTone(r.scores?.quality?.score, r.scores?.quality?.status)} />
                {r.has_job ? (
                  <Badge
                    label={r.scores?.job_match?.status === "scored" ? `Job Match ${r.scores?.job_match?.score}` : "Job Match n/a"}
                    tone={scoreTone(r.scores?.job_match?.score, r.scores?.job_match?.status)}
                  />
                ) : null}
              </View>
            </Pressable>
          ))
        )}
      </Card>

      <Card>
        <Row wrap={false} style={{ justifyContent: "space-between" }}>
          <Heading>Activity</Heading>
          <Btn title="Jobs" variant="ghost" small onPress={() => go(router, "/jobs")} />
        </Row>
        <Muted>
          {uploads?.uploads?.length ?? 0} uploads · {jobs?.jobs?.length ?? 0} saved job postings
        </Muted>
        {recentJobs.length > 0 ? (
          recentJobs.map((j: any) => (
            <Pressable key={j.id} onPress={() => go(router, `/job/${j.id}`)} style={({ pressed }) => [styles.item, pressed && { opacity: 0.7 }]}>
              <View style={{ flex: 1, gap: 3 }}>
                <Text style={styles.itemTitle} numberOfLines={1}>{j.title || "Job posting"}</Text>
                <Muted>
                  {j.employer || "Employer not set"} · {j.requirement_count} requirements
                </Muted>
              </View>
              <Badge label={j.fetch_status === "fetch_failed" ? "Fetch failed" : j.fetch_status === "fetched" ? "Fetched" : "Pasted"} tone={j.fetch_status === "fetch_failed" ? "warning" : "default"} />
            </Pressable>
          ))
        ) : (
          <Muted>No job postings yet. Paste one to check your match and tailor a resume.</Muted>
        )}
      </Card>

      <Card>
        <Heading>Privacy</Heading>
        <Muted>
          {settings?.privacy?.llm_enabled
            ? `AI provider: ${settings.privacy.llm_provider}. Only what is needed for your request is sent.`
            : "No AI provider is connected. Resumes are generated locally from your profile with fixed, transparent rules, and your files stay in this app."}
        </Muted>
        <Muted>Your data is private to this account and can be deleted at any time from Settings.</Muted>
      </Card>
    </Screen>
  );
}

const styles = StyleSheet.create({
  grid: { flexDirection: "row", flexWrap: "wrap", gap: S.sm },
  gridBtn: { flexGrow: 1, flexBasis: 140 },
  item: {
    flexDirection: "row",
    alignItems: "center",
    gap: S.sm,
    paddingVertical: S.sm,
    borderTopWidth: 1,
    borderTopColor: C.border,
  },
  itemTitle: { fontSize: 14, fontWeight: "700", color: C.ink },
});
