import { StyleSheet, Text, View } from "react-native";

import { Badge, Banner, Btn, Card, Chip, Heading, Muted, Row } from "@/components/ui";
import { entrySummary, sectionByType, sectionsOf, SELECTION_KINDS, skillInItems } from "@/lib/resume";
import { C, R, S } from "@/theme";

type Props = {
  resume: any;
  profile: any;
  busy: boolean;
  onOps: (ops: any[], description?: string) => void;
  onRegenerateSection: (sectionId: string) => void;
  onToggleSelection: (ref: string, included: boolean) => void;
};

function datesOf(entry: any): string {
  const start = entry.start_date || "";
  const end = entry.end_date || "";
  if (!start && !end) return "";
  return start && end ? `${start} – ${end}` : start || end;
}

function Bullets({ bullets }: { bullets: any[] }) {
  if (!Array.isArray(bullets) || bullets.length === 0) return null;
  return (
    <View style={{ gap: 3 }}>
      {bullets.map((b: any, i: number) => (
        <Text key={b.id || i} style={styles.bullet}>• {typeof b === "string" ? b : b.text}</Text>
      ))}
    </View>
  );
}

function SectionBody({ section }: { section: any }) {
  const type = section.type;
  if (type === "summary") {
    return section.text ? <Text style={styles.paragraph}>{section.text}</Text> : <Muted>No summary text yet.</Muted>;
  }
  if (type === "skills") {
    const items = (section.items || []).filter((x: any) => typeof x === "string" && x.trim());
    const groups = (section.groups || []).filter((g: any) => g && (g.items || []).length);
    if (!items.length && !groups.length) return <Muted>No skills in this resume yet.</Muted>;
    return (
      <View style={{ gap: S.xs }}>
        {items.length ? (
          <Row>
            {items.map((s: string) => (
              <Chip key={s} label={s} small />
            ))}
          </Row>
        ) : null}
        {groups.map((g: any, gi: number) => (
          <Muted key={gi}>{g.label || g.name || "Skills"}: {(g.items || []).join(", ")}</Muted>
        ))}
      </View>
    );
  }
  const entries = Array.isArray(section.entries) ? section.entries : [];
  if (!entries.length && !section.text) return <Muted>Nothing in this section yet.</Muted>;
  return (
    <View style={{ gap: S.md }}>
      {section.text ? <Text style={styles.paragraph}>{section.text}</Text> : null}
      {entries.map((e: any, i: number) => {
        const heading = type === "experience" ? [e.title, e.company].filter(Boolean).join(" — ") || "Role" : type === "projects" ? e.name || "Project" : type === "education" ? [e.degree, e.field].filter(Boolean).join(", ") || "Education" : type === "certifications" ? e.name || "Certification" : type === "achievements" ? e.name || e.text || "Achievement" : entrySummary(e) || "Entry";
        const sub = type === "education" ? e.institution : type === "experience" ? [e.location, e.employment_type].filter(Boolean).join(" · ") : type === "certifications" ? e.issuer : "";
        const meta = [datesOf(e), e.location && type === "education" ? e.location : "", type === "certifications" ? e.credential_url : ""].filter(Boolean).join(" · ");
        return (
          <View key={e.id || i} style={[styles.entry, e.hidden && { opacity: 0.55 }]}>
            <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
              <Text style={styles.entryTitle}>{heading}</Text>
              {e.hidden ? <Badge label="Hidden" tone="warning" /> : null}
            </Row>
            {sub ? <Muted>{sub}</Muted> : null}
            {meta ? <Muted>{meta}</Muted> : null}
            {type === "education" && e.grade ? <Muted>Grade: {e.grade}</Muted> : null}
            {type === "projects" && e.description ? <Text style={styles.paragraph}>{e.description}</Text> : null}
            {type === "achievements" && e.text && e.name ? <Text style={styles.paragraph}>{e.text}</Text> : null}
            {type === "projects" && e.link ? <Muted>{e.link}</Muted> : null}
            {Array.isArray(e.details) && e.details.length ? (
              <View style={{ gap: 3 }}>
                {e.details.map((d: any, di: number) => (
                  <Text key={di} style={styles.paragraph}>{d}</Text>
                ))}
              </View>
            ) : null}
            {Array.isArray(e.items) && type === "additional" ? (
              <View style={{ gap: 3 }}>
                {e.items.map((d: any, di: number) => (
                  <Text key={di} style={styles.paragraph}>• {d}</Text>
                ))}
              </View>
            ) : null}
            <Bullets bullets={e.bullets} />
            {Array.isArray(e.tools) && e.tools.length ? <Muted>Tools: {e.tools.join(", ")}</Muted> : null}
          </View>
        );
      })}
    </View>
  );
}

function includedMapFor(resume: any, sectionType: string): Record<string, boolean> {
  const sec = sectionByType(resume, sectionType);
  const map: Record<string, boolean> = {};
  for (const e of sec?.entries || []) {
    if (e && e.profile_id) map[e.profile_id] = !e.hidden;
  }
  return map;
}

export function ContentTab({ resume, profile, busy, onOps, onRegenerateSection, onToggleSelection }: Props) {
  const sections = sectionsOf(resume);
  const selection = resume.selection || { include: [], exclude: [] };
  const excludedRefs: string[] = Array.isArray(selection.exclude) ? selection.exclude : [];
  const draftFacts = Array.isArray(resume.draft_only_facts) ? resume.draft_only_facts : [];
  const skillsSec = sectionByType(resume, "skills");
  const skillItems = skillsSec?.items || [];

  return (
    <View style={{ gap: S.lg }}>
      <Banner
        tone="info"
        text="This preview follows the same section order as the exported PDF and DOCX. Hidden sections and excluded items are left out of exports and scores."
      />

      {draftFacts.length > 0 ? (
        <Card>
          <Heading>Draft-only facts</Heading>
          <Muted>Answers you gave for this resume only. They are not in your profile, and they are not printed in exports unless a suggestion adds them as a bullet or skill.</Muted>
          {draftFacts.map((f: any) => (
            <View key={f.id} style={styles.fact}>
              <Text style={styles.smallLabel}>{f.requirement_display || "Requirement"}</Text>
              <Text style={styles.paragraph}>{f.answer}</Text>
            </View>
          ))}
        </Card>
      ) : null}

      <Card>
        <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
          <Heading>Resume preview</Heading>
          <Muted>{resume.template_info?.name || resume.template}</Muted>
        </Row>
        {sections.length === 0 ? <Muted>This resume has no sections yet.</Muted> : null}
        {sections.map((section: any, index: number) => (
          <View key={section.id || index} style={[styles.sectionCard, section.hidden && styles.hiddenCard]}>
            <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
              <Text style={styles.sectionHeading}>{section.heading || section.type}</Text>
              <Row>
                {section.hidden ? <Badge label="Hidden" tone="warning" /> : <Badge label="Shown" tone="success" />}
              </Row>
            </Row>
            {section.hidden ? <Muted>Hidden from this resume, exports and scores. Show it again to include it.</Muted> : null}
            <SectionBody section={section} />
            <Row>
              <Btn
                title={section.hidden ? "Show section" : "Hide section"}
                variant="secondary"
                small
                disabled={busy}
                onPress={() => onOps([{ op: "set_section_hidden", section_id: section.id, hidden: !section.hidden }], `${section.hidden ? "Showed" : "Hid"} ${section.heading || section.type}`)}
              />
              <Btn title="Regenerate section" variant="ghost" small disabled={busy} onPress={() => onRegenerateSection(section.id)} />
            </Row>
          </View>
        ))}
        <Muted>Need finer control? Use the Edit tab to rename headings, reorder sections, edit summary and bullets, add or remove skills.</Muted>
      </Card>

      {profile ? (
        <Card>
          <Heading>Choose what appears in this resume</Heading>
          <Muted>Toggle any profile item in or out. Excluded items stay in your profile and can be added back at any time.</Muted>
          {SELECTION_KINDS.map((k) => {
            const items = Array.isArray(profile[k.collection]) ? profile[k.collection] : [];
            const includedMap = includedMapFor(resume, k.sectionType);
            if (!items.length) return null;
            return (
              <View key={k.type} style={{ gap: S.xs }}>
                <Text style={styles.smallLabel}>{k.label}</Text>
                {items.map((entry: any, i: number) => {
                  const id = entry.id;
                  if (!id) return null;
                  const ref = `${k.singular}:${id}`;
                  const included = Boolean(includedMap[id]) && !excludedRefs.includes(ref);
                  return (
                    <Row key={id || i} wrap={false} style={{ justifyContent: "space-between" }}>
                      <Text style={styles.itemLabel} numberOfLines={2}>{entrySummary(entry) || `Item ${i + 1}`}</Text>
                      <Chip
                        label={included ? "Included" : "Excluded"}
                        tone={included ? "success" : "default"}
                        small
                        onPress={() => {
                          if (!busy) onToggleSelection(ref, included);
                        }}
                      />
                    </Row>
                  );
                })}
              </View>
            );
          })}
          {Array.isArray(profile.skills) && profile.skills.length ? (
            <View style={{ gap: S.xs }}>
              <Text style={styles.smallLabel}>Skills</Text>
              {profile.skills.map((sk: any, i: number) => {
                const id = sk.id;
                if (!id || !sk.name) return null;
                const ref = `skill:${id}`;
                const included = skillInItems(skillItems, sk.name) && !excludedRefs.includes(ref);
                return (
                  <Row key={id || i} wrap={false} style={{ justifyContent: "space-between" }}>
                    <Text style={styles.itemLabel}>{sk.name}</Text>
                    <Chip
                      label={included ? "Included" : "Excluded"}
                      tone={included ? "success" : "default"}
                      small
                      onPress={() => {
                        if (!busy) onToggleSelection(ref, included);
                      }}
                    />
                  </Row>
                );
              })}
            </View>
          ) : null}
        </Card>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  sectionCard: { borderWidth: 1, borderColor: C.border, borderRadius: R.md, padding: S.md, gap: S.sm, backgroundColor: C.surface },
  hiddenCard: { backgroundColor: C.surfaceAlt, borderStyle: "dashed" },
  sectionHeading: { fontSize: 13, fontWeight: "800", color: C.primaryDark, textTransform: "uppercase", letterSpacing: 0.6, flex: 1, paddingRight: S.sm },
  paragraph: { fontSize: 14, color: C.inkSoft, lineHeight: 21 },
  bullet: { fontSize: 14, color: C.inkSoft, lineHeight: 21, paddingLeft: S.xs },
  entry: { gap: 4, borderTopWidth: 1, borderTopColor: C.border, paddingTop: S.sm },
  entryTitle: { fontSize: 14, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
  smallLabel: { fontSize: 11, fontWeight: "700", color: C.muted, textTransform: "uppercase", letterSpacing: 0.4 },
  itemLabel: { fontSize: 13, color: C.inkSoft, flex: 1, paddingRight: S.sm },
  fact: { borderTopWidth: 1, borderTopColor: C.border, paddingTop: S.sm, gap: 2 },
});
