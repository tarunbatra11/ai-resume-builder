import { useRouter } from "expo-router";
import { useState } from "react";

import { Banner, Btn, Card, Chip, Field, Heading, Muted, Row, Screen, Subtitle, Title } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { back, replace } from "@/lib/format";

export default function NewJobScreen() {
  const router = useRouter();
  const [mode, setMode] = useState<"paste" | "url">("paste");
  const [text, setText] = useState("");
  const [url, setUrl] = useState("");
  const [title, setTitle] = useState("");
  const [employer, setEmployer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setError(null);
    if (mode === "paste" && !text.trim()) {
      setError("Paste the job description first.");
      return;
    }
    if (mode === "url" && !url.trim()) {
      setError("Enter the job posting URL first.");
      return;
    }
    setBusy(true);
    try {
      const payload: any = { title: title.trim() || undefined, employer: employer.trim() || undefined };
      if (mode === "paste") payload.text = text.trim();
      else payload.url = url.trim();
      const res = await api.post("/api/jobs/analyze", payload);
      if (res.ok && res.job) {
        replace(router, `/job/${res.job.id}`);
      } else {
        setError(res.error || "The job posting could not be fetched. Try pasting its text instead.");
      }
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen>
      <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
        <Btn title="Back" variant="ghost" small onPress={() => back(router)} />
      </Row>
      <Title>Add a job posting</Title>
      <Subtitle>We identify the required and preferred skills so you can check your match and tailor a resume. The posting is treated as data only — it never counts as proof of your experience.</Subtitle>

      {error ? <Banner tone="danger" text={error} /> : null}

      <Card>
        <Heading>How do you want to add it?</Heading>
        <Row>
          <Chip label="Paste text" active={mode === "paste"} onPress={() => setMode("paste")} />
          <Chip label="From a URL" active={mode === "url"} onPress={() => setMode("url")} />
        </Row>
        {mode === "paste" ? (
          <Field
            label="Job description"
            value={text}
            onChangeText={setText}
            placeholder="Paste the full job description, including responsibilities and requirements"
            multiline
            style={{ minHeight: 220 }}
          />
        ) : (
          <>
            <Field label="Job posting URL" value={url} onChangeText={setUrl} placeholder="https://careers.example.com/jobs/123" keyboardType="url" />
            <Muted>If the page cannot be fetched, the posting is saved so you can paste its text instead.</Muted>
          </>
        )}
        <Field label="Job title (optional)" value={title} onChangeText={setTitle} placeholder="Backend Engineer" />
        <Field label="Employer (optional)" value={employer} onChangeText={setEmployer} placeholder="Acme Corp" />
        <Btn title="Analyze job posting" onPress={() => void submit()} loading={busy} />
      </Card>
    </Screen>
  );
}
