import { useEffect, useState } from "react";
import { StyleSheet, Text, View } from "react-native";

import { Badge, Btn, Card, Chip, Field, Heading, ModalSheet, Muted, Row } from "@/components/ui";
import { entrySummary, sectionsOf } from "@/lib/resume";
import { C, R, S } from "@/theme";

type Props = {
  resume: any;
  busy: boolean;
  onOps: (ops: any[], description?: string) => void;
  onRegenerateSection: (sectionId: string) => void;
};

const CONTACT_FIELDS = ["email", "phone", "location", "linkedin", "github", "portfolio", "website"];

type BulletModal = { mode: "add" | "edit"; sectionId: string; entryId: string; bulletId?: string; title: string };

export function EditTab({ resume, busy, onOps, onRegenerateSection }: Props) {
  const sections = sectionsOf(resume);
  const summarySection = sections.find((s) => s.type === "summary");
  const currentSummary = summarySection?.text || "";
  const skillsSection = sections.find((s) => s.type === "skills");
  const skillItems: string[] = (skillsSection?.items || []).filter((x: any) => typeof x === "string");
  const hiddenContact: Record<string, boolean> = resume.content?.contact?.visible || {};

  const [summaryText, setSummaryText] = useState(currentSummary);
  const [skillInput, setSkillInput] = useState("");
  const [headings, setHeadings] = useState<Record<string, string>>({});
  const [bulletModal, setBulletModal] = useState<BulletModal | null>(null);
  const [bulletText, setBulletText] = useState("");

  useEffect(() => {
    setSummaryText(currentSummary);
    const next: Record<string, string> = {};
    for (const s of sections) next[s.id] = s.heading || "";
    setHeadings(next);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [resume.id, resume.revision]);

  function addSkill() {
    const name = skillInput.trim();
    if (!name) return;
    onOps([{ op: "add_skill", skill: name }], `Added skill: ${name}`);
    setSkillInput("");
  }

  function openBulletModal(modal: BulletModal, initialText: string) {
    setBulletModal(modal);
    setBulletText(initialText);
  }

  function saveBullet() {
    if (!bulletModal) return;
    const text = bulletText.trim();
    if (!text) return;
    if (bulletModal.mode === "add") {
      onOps([{ op: "add_bullet", section_id: bulletModal.sectionId, entry_id: bulletModal.entryId, text }], "Added a bullet");
      setBulletModal(null);
      setBulletText("");
      return;
    }
    if (bulletModal.bulletId) {
      onOps([{ op: "edit_bullet", section_id: bulletModal.sectionId, entry_id: bulletModal.entryId, bullet_id: bulletModal.bulletId, text }], "Edited a bullet");
    }
    setBulletModal(null);
    setBulletText("");
  }

  const editableSections = sections.filter((s) => s.type === "experience" || s.type === "projects");

  return (
    <View style={{ gap: S.lg }}>
      <Card>
        <Heading>Professional summary</Heading>
        <Muted>Write it in your own words. The summary is stored only on this resume and never changes your profile.</Muted>
        <Field value={summaryText} onChangeText={setSummaryText} multiline placeholder="Backend engineer with experience building reliable services…" />
        <Row>
          <Btn
            title="Save summary"
            small
            disabled={busy || summaryText.trim() === (currentSummary || "").trim() || !summaryText.trim()}
            onPress={() => onOps([{ op: "set_summary", text: summaryText.trim() }], "Edited summary")}
          />
          <Btn title="Reset" variant="secondary" small disabled={busy || summaryText === currentSummary} onPress={() => setSummaryText(currentSummary)} />
        </Row>
      </Card>

      <Card>
        <Heading>Sections</Heading>
        <Muted>Rename headings, reorder sections, hide them, or regenerate a section from your profile.</Muted>
        {sections.map((section: any, index: number) => (
          <View key={section.id} style={styles.subCard}>
            <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
              <Text style={styles.subTitle}>{section.heading || section.type}</Text>
              {section.hidden ? <Badge label="Hidden" tone="warning" /> : null}
            </Row>
            <Field
              label="Section heading"
              value={headings[section.id] ?? section.heading ?? ""}
              onChangeText={(t) => setHeadings((prev) => ({ ...prev, [section.id]: t }))}
              placeholder={section.heading}
            />
            <Row>
              <Btn
                title="Save heading"
                small
                disabled={busy || !(headings[section.id] || "").trim() || (headings[section.id] || "").trim() === (section.heading || "")}
                onPress={() => onOps([{ op: "set_heading", section_id: section.id, heading: (headings[section.id] || "").trim() }], "Renamed a section")}
              />
              <Btn title="Move up" variant="secondary" small disabled={busy || index === 0} onPress={() => onOps([{ op: "move_section", section_id: section.id, position: index - 1 }], "Reordered sections")} />
              <Btn title="Move down" variant="secondary" small disabled={busy || index === sections.length - 1} onPress={() => onOps([{ op: "move_section", section_id: section.id, position: index + 1 }], "Reordered sections")} />
              <Btn
                title={section.hidden ? "Show" : "Hide"}
                variant="secondary"
                small
                disabled={busy}
                onPress={() => onOps([{ op: "set_section_hidden", section_id: section.id, hidden: !section.hidden }], `${section.hidden ? "Showed" : "Hid"} a section`)}
              />
              <Btn title="Regenerate" variant="ghost" small disabled={busy} onPress={() => onRegenerateSection(section.id)} />
            </Row>
          </View>
        ))}
        {sections.length === 0 ? <Muted>No sections to organize.</Muted> : null}
      </Card>

      <Card>
        <Heading>Skills</Heading>
        <Muted>Add or remove skills on this resume. Only add skills you can back up in an interview.</Muted>
        {skillItems.length === 0 ? <Muted>No skills in this resume yet.</Muted> : null}
        {skillItems.map((s) => (
          <Row key={s} wrap={false} style={{ justifyContent: "space-between" }}>
            <Text style={styles.itemLabel}>{s}</Text>
            <Btn title="Remove" variant="danger" small disabled={busy} onPress={() => onOps([{ op: "remove_skill", skill: s }], `Removed skill: ${s}`)} />
          </Row>
        ))}
        <Row wrap={false}>
          <Field containerStyle={{ flex: 1 }} label="Add a skill" value={skillInput} onChangeText={setSkillInput} placeholder="e.g. Terraform" onSubmitEditing={addSkill} />
          <Btn title="Add skill" small disabled={busy || !skillInput.trim()} onPress={addSkill} style={{ marginTop: 18 }} />
        </Row>
      </Card>

      <Card>
        <Heading>Contact visibility on this resume</Heading>
        <Muted>Choose which contact details appear in the header. Your profile itself is unchanged.</Muted>
        <Row>
          {CONTACT_FIELDS.map((k) => {
            const visible = hiddenContact[k] !== false;
            return (
              <Chip
                key={k}
                label={visible ? `${k}: shown` : `${k}: hidden`}
                tone={visible ? "success" : "default"}
                small
                onPress={() => {
                  if (!busy) onOps([{ op: "set_contact_visibility", key: k, visible: !visible }], `${visible ? "Hid" : "Showed"} contact field: ${k}`);
                }}
              />
            );
          })}
        </Row>
      </Card>

      {editableSections.map((section: any) => (
        <Card key={section.id}>
          <Heading>{section.heading || (section.type === "experience" ? "Experience" : "Projects")} bullets</Heading>
          <Muted>Edit, reorder, add or remove bullets. Every change is a separate version you can undo.</Muted>
          {(!section.entries || section.entries.length === 0) ? <Muted>No entries in this section.</Muted> : null}
          {(section.entries || []).map((entry: any) => (
            <View key={entry.id} style={[styles.subCard, entry.hidden && { opacity: 0.6 }]}>
              <Text style={styles.subTitle}>{entrySummary(entry)}</Text>
              {(!entry.bullets || entry.bullets.length === 0) ? <Muted>No bullets yet.</Muted> : null}
              {(entry.bullets || []).map((b: any, bi: number) => (
                <View key={b.id || bi} style={styles.bulletRow}>
                  <Text style={styles.bulletText}>• {b.text}</Text>
                  <Row>
                    <Btn title="Up" variant="secondary" small disabled={busy || bi === 0} onPress={() => onOps([{ op: "move_bullet", section_id: section.id, entry_id: entry.id, bullet_id: b.id, direction: "up" }], "Reordered bullets")} />
                    <Btn title="Down" variant="secondary" small disabled={busy || bi === entry.bullets.length - 1} onPress={() => onOps([{ op: "move_bullet", section_id: section.id, entry_id: entry.id, bullet_id: b.id, direction: "down" }], "Reordered bullets")} />
                    <Btn title="Edit" variant="secondary" small disabled={busy} onPress={() => openBulletModal({ mode: "edit", sectionId: section.id, entryId: entry.id, bulletId: b.id, title: "Edit bullet" }, b.text || "")} />
                    <Btn title="Remove" variant="danger" small disabled={busy} onPress={() => onOps([{ op: "delete_bullet", section_id: section.id, entry_id: entry.id, bullet_id: b.id }], "Removed a bullet")} />
                  </Row>
                </View>
              ))}
              <Btn title="Add bullet" variant="secondary" small disabled={busy} onPress={() => openBulletModal({ mode: "add", sectionId: section.id, entryId: entry.id, title: "Add bullet" }, "")} style={{ alignSelf: "flex-start" }} />
            </View>
          ))}
        </Card>
      ))}

      <ModalSheet
        visible={Boolean(bulletModal)}
        title={bulletModal?.title || "Bullet"}
        onClose={() => setBulletModal(null)}
        footer={
          <Row wrap={false} style={{ justifyContent: "flex-end" }}>
            <Btn title="Cancel" variant="secondary" small onPress={() => setBulletModal(null)} />
            <Btn title={bulletModal?.mode === "add" ? "Add bullet" : "Save bullet"} small loading={busy} disabled={busy || !bulletText.trim()} onPress={saveBullet} />
          </Row>
        }
      >
        <Field
          label="Bullet text"
          value={bulletText}
          onChangeText={setBulletText}
          multiline
          placeholder="Describe something real you did, ideally with a concrete result."
          autoFocus
        />
        <Muted>Keep bullets truthful and specific. Numbers are good when you know them.</Muted>
      </ModalSheet>
    </View>
  );
}

const styles = StyleSheet.create({
  subCard: { borderWidth: 1, borderColor: C.border, borderRadius: R.md, padding: S.md, gap: S.sm, backgroundColor: C.surfaceAlt },
  subTitle: { fontSize: 14, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
  itemLabel: { fontSize: 14, color: C.inkSoft, flex: 1, paddingRight: S.sm },
  bulletRow: { borderTopWidth: 1, borderTopColor: C.border, paddingTop: S.sm, gap: S.xs },
  bulletText: { fontSize: 13, color: C.inkSoft, lineHeight: 19 },
});
