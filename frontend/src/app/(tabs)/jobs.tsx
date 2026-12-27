import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { Badge, Banner, Btn, Card, EmptyState, Heading, Loading, Muted, Row, Screen, Subtitle, Title } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { fmtDate, go } from "@/lib/format";
import { C, S } from "@/theme";

export default function JobsScreen() {
  const router = useRouter();
  const [jobs, setJobs] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await api.get("/api/jobs");
      setJobs(res.jobs || []);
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

  return (
    <Screen refreshing={refreshing} onRefresh={() => { setRefreshing(true); void load(); }}>
      <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <View style={{ flex: 1, gap: 2 }}>
          <Title>Jobs</Title>
          <Subtitle>Paste a job posting to see required skills and tailor a resume.</Subtitle>
        </View>
        <Btn title="Add job" onPress={() => go(router, "/job/new")} />
      </Row>

      {error ? <Banner tone="danger" text={error} actionLabel="Retry" onAction={() => void load()} /> : null}

      {loading ? (
        <Loading label="Loading job postings…" />
      ) : jobs.length === 0 ? (
        <EmptyState
          title="No job postings yet"
          text="Add a job posting by pasting its text or sharing its URL. You can edit the requirements before tailoring a resume."
          actionLabel="Add job posting"
          onAction={() => go(router, "/job/new")}
        />
      ) : (
        jobs.map((j: any) => (
          <Card key={j.id}>
            <Pressable onPress={() => go(router, `/job/${j.id}`)} style={({ pressed }) => [{ gap: 6 }, pressed && { opacity: 0.75 }]}>
              <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                <Text style={styles.name} numberOfLines={2}>{j.title || "Untitled job posting"}</Text>
                <Badge
                  label={j.fetch_status === "fetch_failed" ? "Fetch failed" : j.fetch_status === "fetched" ? "Fetched" : "Pasted"}
                  tone={j.fetch_status === "fetch_failed" ? "warning" : j.can_paste && j.failed ? "warning" : "default"}
                />
              </Row>
              <Muted>{j.employer || "Employer not specified"} · updated {fmtDate(j.updated_at)}</Muted>
              <Row>
                <Badge label={`${j.required_count} required`} tone={j.required_count > 0 ? "primary" : "default"} />
                <Badge label={`${j.preferred_count} preferred`} />
                {j.failed ? <Badge label="Needs pasted text" tone="warning" /> : null}
              </Row>
            </Pressable>
            <Row>
              <Btn title="Open job" small onPress={() => go(router, `/job/${j.id}`)} />
              <Btn title="Analyze another" variant="secondary" small onPress={() => go(router, "/job/new")} />
            </Row>
          </Card>
        ))
      )}
    </Screen>
  );
}

const styles = StyleSheet.create({
  name: { fontSize: 16, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
});
