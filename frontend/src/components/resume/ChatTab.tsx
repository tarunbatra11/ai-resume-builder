import { useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Badge, Banner, Btn, Card, Chip, Field, Heading, Muted, Row } from "@/components/ui";
import { proposalKindLabel } from "@/lib/resume";
import { C, R, S } from "@/theme";

type Props = {
  resume: any;
  busy: boolean;
  pendingCount: number;
  onSend: (message: string) => Promise<boolean>;
  onDecide: (editIds: string[] | null, accept: boolean) => Promise<boolean>;
};

const QUICK_PROMPTS = [
  "Shorten to one page",
  "Use the modern template",
  "Add another project",
  "Remove the certifications section",
  "Rewrite my summary",
];

export function ChatTab({ resume, busy, pendingCount, onSend, onDecide }: Props) {
  const messages: any[] = Array.isArray(resume.chat) ? resume.chat : [];
  const [input, setInput] = useState("");
  const [decidingId, setDecidingId] = useState<string | null>(null);

  async function send(text?: string) {
    const message = (text ?? input).trim();
    if (!message || busy) return;
    const ok = await onSend(message);
    if (ok) setInput("");
  }

  async function decideOne(prop: any, accept: boolean) {
    if (busy || decidingId) return;
    setDecidingId(`${prop.edit_id}:${accept ? "a" : "r"}`);
    await onDecide([prop.edit_id], accept);
    setDecidingId(null);
  }

  async function decideAll(accept: boolean) {
    if (busy || pendingCount === 0) return;
    setDecidingId(accept ? "all-a" : "all-r");
    await onDecide(null, accept);
    setDecidingId(null);
  }

  return (
    <View style={{ gap: S.lg }}>
      {pendingCount > 0 ? (
        <Banner tone="warning" text={`You have ${pendingCount} suggestion${pendingCount === 1 ? "" : "s"} waiting for your approval. Nothing changes until you accept.`}>
          <Row>
            <Btn title="Accept all" small loading={decidingId === "all-a"} disabled={busy || Boolean(decidingId)} onPress={() => void decideAll(true)} />
            <Btn title="Reject all" variant="secondary" small loading={decidingId === "all-r"} disabled={busy || Boolean(decidingId)} onPress={() => void decideAll(false)} />
          </Row>
        </Banner>
      ) : null}

      <Card>
        <Heading>Editing assistant</Heading>
        <Muted>
          Ask for edits in plain language: shorten the resume, switch templates, add or remove skills, add a project, rewrite the summary, hide or move a section.
        </Muted>
        <Muted>
          It works only from your profile and the changes you approve. It will not invent experience, numbers or skills, and every suggestion waits for your yes before it is applied.
        </Muted>
        <Row>
          {QUICK_PROMPTS.map((p) => (
            <Chip key={p} label={p} small onPress={() => { if (!busy) void send(p); }} />
          ))}
        </Row>
      </Card>

      {messages.length === 0 ? (
        <Card>
          <Muted>No messages yet. Try one of the quick prompts above or write your own request.</Muted>
        </Card>
      ) : (
        messages.map((m: any, mi: number) => {
          const isUser = m.role === "user";
          return (
            <View key={m.id || mi} style={{ gap: S.xs }}>
              <Text style={styles.sender}>{isUser ? "You" : "Assistant"}</Text>
              <View style={[styles.bubble, isUser ? styles.userBubble : styles.assistantBubble]}>
                <Text style={[styles.messageText, isUser && { color: "#FFFFFF" }]}>{m.text}</Text>
              </View>
              {(m.proposals || []).map((prop: any) => {
                const pending = prop.status === "pending";
                const accepted = prop.status === "accepted";
                const rejected = prop.status === "rejected";
                return (
                  <View key={prop.edit_id} style={styles.proposal}>
                    <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                      <Text style={styles.proposalTitle}>{prop.description || "Suggested edit"}</Text>
                      <Badge
                        label={pending ? "Needs approval" : accepted ? "Accepted" : rejected ? "Rejected" : prop.status || "Decided"}
                        tone={pending ? "warning" : accepted ? "success" : "default"}
                      />
                    </Row>
                    <Row>
                      <Chip label={proposalKindLabel(prop.kind)} small />
                      {prop.template ? <Chip label={`Template: ${prop.template}`} small /> : null}
                      {prop.section_id ? <Chip label={`Section: ${prop.section_id.replace(/^sec_/, "")}`} small /> : null}
                    </Row>
                    {pending ? (
                      <Row>
                        <Btn title="Accept" small loading={decidingId === `${prop.edit_id}:a`} disabled={busy || Boolean(decidingId)} onPress={() => void decideOne(prop, true)} />
                        <Btn title="Reject" variant="secondary" small loading={decidingId === `${prop.edit_id}:r`} disabled={busy || Boolean(decidingId)} onPress={() => void decideOne(prop, false)} />
                      </Row>
                    ) : null}
                  </View>
                );
              })}
            </View>
          );
        })
      )}

      <Card>
        <Field
          label="Message"
          value={input}
          onChangeText={setInput}
          placeholder="e.g. shorten to one page, or use the modern template"
          multiline
        />
        <Row>
          <Btn title={busy ? "Sending…" : "Send"} loading={busy} disabled={busy || !input.trim()} onPress={() => void send()} />
          <Btn title="Clear" variant="ghost" small disabled={busy || !input} onPress={() => setInput("")} />
        </Row>
        <Muted>Accepted suggestions can be undone from the editor header. Scores may be marked outdated until you press Review again.</Muted>
      </Card>
    </View>
  );
}

const styles = StyleSheet.create({
  sender: { fontSize: 11, fontWeight: "700", color: C.muted, textTransform: "uppercase", letterSpacing: 0.4 },
  bubble: { borderRadius: R.md, padding: S.md, maxWidth: "94%" },
  userBubble: { backgroundColor: C.primary, alignSelf: "flex-end" },
  assistantBubble: { backgroundColor: C.surfaceAlt, borderWidth: 1, borderColor: C.border, alignSelf: "flex-start" },
  messageText: { fontSize: 14, lineHeight: 21, color: C.inkSoft },
  proposal: { borderWidth: 1, borderColor: "#FDE68A", borderRadius: R.md, padding: S.md, gap: S.xs, backgroundColor: C.warningSoft, marginTop: S.xs },
  proposalTitle: { fontSize: 13, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
});
