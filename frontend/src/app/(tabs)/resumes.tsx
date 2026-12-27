import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { Badge, Banner, Btn, Card, Chip, EmptyState, Field, Heading, Loading, ModalSheet, Muted, Row, Screen, Subtitle, Title } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { confirmAction, fmtDate, go, kindLabel, scoreTone } from "@/lib/format";
import { C, S } from "@/theme";

const KIND_FILTERS = [
  { id: "", label: "All" },
  { id: "general", label: "General" },
  { id: "tailored", label: "Tailored" },
  { id: "regenerated", label: "Regenerated" },
  { id: "upload_copy", label: "Upload copies" },
];

const SORTS = [
  { id: "updated", label: "Updated" },
  { id: "created", label: "Created" },
  { id: "name", label: "Name" },
];

export default function ResumesScreen() {
  const router = useRouter();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [kind, setKind] = useState("");
  const [searchText, setSearchText] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("updated");
  const [renaming, setRenaming] = useState<any>(null);
  const [renameText, setRenameText] = useState("");

  const load = useCallback(
    async (next?: { kind?: string; search?: string; sort?: string }) => {
      const k = next?.kind ?? kind;
      const s = next?.search ?? search;
      const so = next?.sort ?? sort;
      try {
        const params: string[] = [];
        if (k) params.push(`kind=${encodeURIComponent(k)}`);
        if (s) params.push(`search=${encodeURIComponent(s)}`);
        if (so) params.push(`sort=${encodeURIComponent(so)}`);
        const res = await api.get(`/api/resumes${params.length ? `?${params.join("&")}` : ""}`);
        setData(res);
        setError(null);
      } catch (e) {
        setError(errorMessage(e));
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [kind, search, sort],
  );

  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );

  function applyKind(next: string) {
    setKind(next);
    void load({ kind: next });
  }

  function applySort(next: string) {
    setSort(next);
    void load({ sort: next });
  }

  function applySearch() {
    const s = searchText.trim();
    setSearch(s);
    void load({ search: s });
  }

  async function duplicate(r: any) {
    setBusy(true);
    try {
      const res = await api.post(`/api/resumes/${r.id}/duplicate`, {});
      go(router, `/resume/${res.resume.id}`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function remove(r: any) {
    const ok = await confirmAction("Delete resume?", `"${r.display_name}" will be permanently deleted. Your career profile and uploaded originals are not affected.`);
    if (!ok) return;
    setBusy(true);
    try {
      await api.delete(`/api/resumes/${r.id}`);
      await load();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  async function saveRename() {
    if (!renaming) return;
    const name = renameText.trim();
    if (!name) {
      setError("Enter a name for the resume.");
      return;
    }
    setBusy(true);
    try {
      await api.patch(`/api/resumes/${renaming.id}`, { display_name: name });
      setRenaming(null);
      await load();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  const counts = data?.counts || {};
  const resumes = data?.resumes || [];

  return (
    <Screen refreshing={refreshing} onRefresh={() => { setRefreshing(true); void load(); }}>
      <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <View style={{ flex: 1, gap: 2 }}>
          <Title>Resumes</Title>
          <Subtitle>{counts.all ?? 0} generated · {counts.uploads ?? 0} uploaded originals</Subtitle>
        </View>
        <Btn title="New resume" onPress={() => go(router, "/resume/new")} />
      </Row>

      {error ? <Banner tone="danger" text={error} actionLabel="Retry" onAction={() => void load()} /> : null}

      <Card>
        <Field
          label="Search"
          value={searchText}
          onChangeText={setSearchText}
          placeholder="Search by resume name"
          onSubmitEditing={applySearch}
          returnKeyType="search"
        />
        <Row>
          <Btn title="Search" variant="secondary" small onPress={applySearch} />
          {search ? <Btn title="Clear" variant="ghost" small onPress={() => { setSearchText(""); setSearch(""); void load({ search: "" }); }} /> : null}
        </Row>
        <Row>
          {KIND_FILTERS.map((f) => (
            <Chip key={f.id || "all"} label={f.label} active={kind === f.id} onPress={() => applyKind(f.id)} />
          ))}
        </Row>
        <Row>
          <Muted>Sort</Muted>
          {SORTS.map((s) => (
            <Chip key={s.id} label={s.label} active={sort === s.id} onPress={() => applySort(s.id)} />
          ))}
        </Row>
      </Card>

      {loading ? (
        <Loading label="Loading resumes…" />
      ) : resumes.length === 0 ? (
        <EmptyState
          title={search || kind ? "No resumes match those filters" : "No resumes yet"}
          text={search || kind ? "Try another search or filter." : "Create a general resume from your profile, or tailor one to a job posting."}
          actionLabel={search || kind ? "Clear filters" : "New resume"}
          onAction={search || kind ? () => { setSearchText(""); setSearch(""); setKind(""); void load({ search: "", kind: "" }); } : () => go(router, "/resume/new")}
        />
      ) : (
        resumes.map((r: any) => (
          <Card key={r.id}>
            <Pressable onPress={() => go(router, `/resume/${r.id}`)} style={({ pressed }) => [{ gap: 6 }, pressed && { opacity: 0.75 }]}>
              <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                <Text style={styles.name} numberOfLines={2}>{r.display_name}</Text>
                <Chip label={kindLabel(r.kind)} small active={r.kind === "tailored"} />
              </Row>
              <Muted>
                {r.template_info?.name || r.template} · updated {fmtDate(r.updated_at)} · revision {r.revision}
              </Muted>
              {r.has_job && r.job ? (
                <Muted numberOfLines={1}>For {r.job.title || "Job"}{r.job.employer ? ` at ${r.job.employer}` : ""}</Muted>
              ) : null}
              <Row>
                <Badge label={`Quality ${r.scores?.quality?.score ?? "—"}`} tone={scoreTone(r.scores?.quality?.score, r.scores?.quality?.status)} />
                {r.has_job ? (
                  <Badge
                    label={r.scores?.job_match?.status === "scored" ? `Job Match ${r.scores?.job_match?.score}` : "Job Match unavailable"}
                    tone={scoreTone(r.scores?.job_match?.score, r.scores?.job_match?.status)}
                  />
                ) : (
                  <Badge label="No job linked" />
                )}
                {r.scores?.quality?.outdated || r.scores?.job_match?.outdated ? <Badge label="Review outdated" tone="warning" /> : null}
                {r.parent_id ? <Badge label="Made from another resume" /> : null}
              </Row>
            </Pressable>
            <Row>
              <Btn title="Open" small onPress={() => go(router, `/resume/${r.id}`)} />
              <Btn title="Rename" variant="secondary" small disabled={busy} onPress={() => { setRenaming(r); setRenameText(r.display_name); }} />
              <Btn title="Duplicate" variant="secondary" small disabled={busy} onPress={() => void duplicate(r)} />
              <Btn title="Delete" variant="danger" small disabled={busy} onPress={() => void remove(r)} />
            </Row>
          </Card>
        ))
      )}

      <ModalSheet
        visible={Boolean(renaming)}
        title="Rename resume"
        onClose={() => setRenaming(null)}
        footer={
          <Row wrap={false} style={{ justifyContent: "flex-end" }}>
            <Btn title="Cancel" variant="secondary" small onPress={() => setRenaming(null)} />
            <Btn title="Save name" small loading={busy} onPress={() => void saveRename()} />
          </Row>
        }
      >
        <Field label="Resume name" value={renameText} onChangeText={setRenameText} placeholder="e.g. Backend Engineer — Acme Corp" autoFocus />
      </ModalSheet>
    </Screen>
  );
}

const styles = StyleSheet.create({
  name: { fontSize: 16, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
});
