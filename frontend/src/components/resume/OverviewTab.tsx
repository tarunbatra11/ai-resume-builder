import { useEffect, useState } from "react";
import { StyleSheet, Switch, Text, View } from "react-native";

import { Badge, Banner, Btn, Card, Chip, Field, Heading, Muted, Row } from "@/components/ui";
import { atsTone, checkTone, fmtDate, requirementTone, scoreTone, templateLabel } from "@/lib/format";
import { SECTION_TYPE_LABELS } from "@/lib/resume";
import { C, R, S } from "@/theme";

type Props = {
  resume: any;
  scores: any;
  suggestions: any[];
  templates: any[];
  versions: any[];
  exports: any[];
  busy: boolean;
  onReassess: () => void;
  onApplySuggestion: (s: any) => void;
  onDismissSuggestion: (s: any) => void;
  onSwitchTemplate: (template: string) => void;
  onAnswer: (requirementId: string, text: string, saveToProfile: boolean) => Promise<boolean>;
  onExport: (format: "pdf" | "docx", template: string | null) => Promise<any | null>;
  onDownload: (rec: any) => void;
  onRestoreVersion: (versionId: string) => void;
};

function RequirementRow({ req, busy, onAnswer }: { req: any; busy: boolean; onAnswer: Props["onAnswer"] }) {
  const [text, setText] = useState("");
  const [saveToProfile, setSaveToProfile] = useState(false);
  const [saving, setSaving] = useState(false);
  const evidence = Array.isArray(req.evidence) ? req.evidence : [];

  async function submit() {
    if (!text.trim() || saving) return;
    setSaving(true);
    const ok = await onAnswer(req.id, text.trim(), saveToProfile);
    if (ok) {
      setText("");
      setSaveToProfile(false);
    }
    setSaving(false);
  }

  return (
    <View style={styles.reqCard}>
      <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <Text style={styles.reqTitle}>{req.display || req.text || "Requirement"}</Text>
        <Badge label={req.priority === "required" ? "Required" : "Preferred"} tone={req.priority === "required" ? "primary" : "default"} />
      </Row>
      <Row>
        <Badge
          label={req.status === "full" ? "Meets" : req.status === "partial" ? "Partly meets" : "Not yet supported"}
          tone={requirementTone(req.status)}
        />
        <Chip label={`${req.earned ?? 0} / ${req.weight ?? 0} pts`} small />
        {req.supported ? (
          <Badge label={req.shown_in_draft ? "Shown in this resume" : "Not shown in this resume"} tone={req.shown_in_draft ? "success" : "warning"} />
        ) : null}
      </Row>
      {req.note ? <Muted>{req.note}</Muted> : null}
      {evidence.length > 0 ? (
        <View style={{ gap: 4 }}>
          <Text style={styles.smallLabel}>Evidence from your profile</Text>
          {evidence.map((e: any, i: number) => (
            <Text key={e.ref || i} style={styles.evidence}>
              {e.label ? `${e.label}: ` : ""}{e.text || e.why || e.ref}
            </Text>
          ))}
        </View>
      ) : null}
      {req.supported ? (
        req.draft_assessment === "missing" || req.draft_assessment === "incomplete" ? (
          <Banner tone="warning" text={req.draft_note || req.suggested_edit || "This is supported by your profile but not clearly shown in the resume yet. Apply the suggestion below."} />
        ) : null
      ) : (
        <View style={{ gap: S.xs }}>
          <Text style={styles.smallLabel}>Ask yourself</Text>
          <Muted>{req.gap_question || `Do you have experience with ${req.display || "this requirement"}?`}</Muted>
          <Field
            label="Your answer"
            value={text}
            onChangeText={setText}
            placeholder="Only add something real you did. If not, leave this blank."
            multiline
          />
          <Row wrap={false} style={{ justifyContent: "space-between" }}>
            <Row wrap={false} style={{ flex: 1 }}>
              <Switch value={saveToProfile} onValueChange={setSaveToProfile} trackColor={{ true: C.primary }} />
              <Muted style={{ flex: 1 }}>Also save this to my profile as an achievement</Muted>
            </Row>
          </Row>
          <Btn title={saveToProfile ? "Save answer and add to profile" : "Save answer for this resume only"} small loading={saving || busy} disabled={busy || saving || !text.trim()} onPress={() => void submit()} />
        </View>
      )}
    </View>
  );
}

export function OverviewTab({
  resume,
  scores,
  suggestions,
  templates,
  versions,
  exports,
  busy,
  onReassess,
  onApplySuggestion,
  onDismissSuggestion,
  onSwitchTemplate,
  onAnswer,
  onExport,
  onDownload,
  onRestoreVersion,
}: Props) {
  const quality = scores?.quality || {};
  const jobMatch = scores?.job_match || null;
  const [exportFormat, setExportFormat] = useState<"pdf" | "docx">("pdf");
  const [exportTemplate, setExportTemplate] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [downloading, setDownloading] = useState<string | null>(null);

  useEffect(() => {
    setExportTemplate(null);
  }, [resume.id]);

  async function runExport() {
    setExporting(true);
    await onExport(exportFormat, exportTemplate);
    setExporting(false);
  }

  function handleDownload(rec: any) {
    setDownloading(rec.id);
    onDownload(rec);
    setTimeout(() => setDownloading((cur) => (cur === rec.id ? null : cur)), 1500);
  }

  const latestExport = exports && exports.length ? exports[0] : null;
  const ats = latestExport?.ats_check || null;
  const outdated = Boolean(scores?.any_outdated);
  const layout = resume.layout || {};

  return (
    <View style={{ gap: S.lg }}>
      {outdated ? (
        <Banner
          tone="warning"
          text={scores?.quality?.outdated ? quality.outdated_reason || "The resume changed after the last review. Press Review again." : jobMatch?.outdated_reason || "Your profile, job or answers changed. Press Review again."}
          actionLabel="Review again"
          onAction={onReassess}
        />
      ) : null}
      {layout?.overflow ? <Banner tone="warning" text={layout.warning || `This template makes the resume ${layout.pages} pages long.`} /> : null}

      <Card>
        <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
          <Heading>Resume Quality</Heading>
          <Badge label={quality.status === "scored" ? `${quality.score} / 100` : quality.label || "Not scored"} tone={scoreTone(quality.score, quality.status)} />
        </Row>
        {quality.status === "scored" ? (
          <>
            <Row>
              <Chip label={`${quality.passed} passed`} tone="success" small />
              <Chip label={`${quality.partial} partial`} tone="warning" small />
              <Chip label={`${quality.failed} failed`} tone="danger" small />
              <Chip label={`${quality.not_applicable ?? 0} not applicable`} small />
            </Row>
            {quality.checks?.map((c: any) => (
              <View key={c.id} style={styles.checkRow}>
                <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                  <Text style={styles.checkLabel}>{c.label}</Text>
                  <Badge
                    label={c.status === "pass" ? "Pass" : c.status === "partial" ? "Partial" : c.status === "fail" ? "Fix" : "N/A"}
                    tone={checkTone(c.status)}
                  />
                </Row>
                {c.feedback ? <Muted>{c.feedback}</Muted> : null}
              </View>
            ))}
          </>
        ) : (
          <Muted>{quality.note || "Complete the resume and review again to see a score."}</Muted>
        )}
        <Muted>Scores are guidance, not a guarantee. Review outdated after edits until you press Review again.</Muted>
      </Card>

      <Card>
        <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
          <Heading>Job Match</Heading>
          {jobMatch ? (
            <Badge
              label={jobMatch.status === "scored" ? `${jobMatch.score}%` : jobMatch.label || "Unavailable"}
              tone={scoreTone(jobMatch.score, jobMatch.status)}
            />
          ) : null}
        </Row>
        {!jobMatch ? (
          <Muted>This is a general resume with no job posting linked. Tailor a resume to a job to see Job Match and gap questions.</Muted>
        ) : jobMatch.status !== "scored" ? (
          <Muted>{jobMatch.note || jobMatch.summary_text || "Job Match is unavailable until clear requirements are added."}</Muted>
        ) : (
          <>
            {jobMatch.summary_text ? <Text style={styles.jmSummary}>{jobMatch.summary_text}</Text> : null}
            <Row>
              <Chip label={`${jobMatch.earned} / ${jobMatch.total_weight} weight units`} small />
              {jobMatch.shown_summary?.label ? <Chip label={jobMatch.shown_summary.label} tone="primary" small /> : null}
              {jobMatch.outdated ? <Chip label="Review outdated" tone="warning" small /> : null}
            </Row>
            {jobMatch.shown_summary?.summary ? <Muted>{jobMatch.shown_summary.summary}</Muted> : null}
            {jobMatch.unmet_mandatory?.length ? (
              <Banner
                tone="danger"
                text={`Mandatory minimum not met: ${jobMatch.unmet_mandatory.map((u: any) => u.display || u.text).join("; ")}`}
              />
            ) : null}
            {jobMatch.requirements?.map((req: any) => (
              <RequirementRow key={req.id} req={req} busy={busy} onAnswer={onAnswer} />
            ))}
          </>
        )}
        {jobMatch ? <Muted>Job Match asks only about requirements from the posting. Postings are never treated as evidence of your experience.</Muted> : null}
      </Card>

      <Card>
        <Heading>Suggestions</Heading>
        {suggestions.length === 0 ? <Muted>No open suggestions. Dismissed ones stay hidden unless the issue changes.</Muted> : null}
        {suggestions.map((s: any) => {
          const isQuestion = s.kind === "question";
          const tplAction = s.action && s.action.type === "set_template" ? s.action : null;
          const canApply = !isQuestion && !tplAction && (s.source === "job_match" ? s.kind === "draft" : true);
          return (
            <View key={s.id} style={styles.suggestion}>
              <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                <Text style={styles.suggestionTitle}>{s.title || "Suggestion"}</Text>
                <Badge label={s.source === "job_match" ? (isQuestion ? "Gap question" : "Draft edit") : "Quality"} tone={isQuestion ? "warning" : "primary"} />
              </Row>
              <Muted>{s.text}</Muted>
              {isQuestion ? <Muted>Answer this gap in the Job Match section above — nothing is added unless you confirm it is true.</Muted> : null}
              <Row>
                {tplAction ? <Btn title={tplAction.label || `Switch to ${templateLabel(templates, tplAction.template)}`} small disabled={busy} onPress={() => onSwitchTemplate(tplAction.template)} /> : null}
                {canApply ? <Btn title={s.kind === "draft" ? "Apply to resume" : "Apply suggestion"} small disabled={busy} onPress={() => onApplySuggestion(s)} /> : null}
                <Btn title="Dismiss" variant="ghost" small disabled={busy} onPress={() => onDismissSuggestion(s)} />
              </Row>
            </View>
          );
        })}
        {jobMatch?.status === "scored" && suggestions.some((s: any) => s.source === "job_match" && s.kind === "draft") ? (
          <Muted>Applying a draft edit changes only this resume. Draft-only answers stay off your profile unless you chose to save them there.</Muted>
        ) : null}
      </Card>

      <Card>
        <Heading>Template</Heading>
        <Muted>Switching a template changes the layout only. Your text stays exactly the same and you can undo it.</Muted>
        <Row>
          {(templates || []).map((t: any) => (
            <Chip
              key={t.id}
              label={t.ats_friendly === false ? `${t.name} (not ATS)` : t.name}
              active={resume.template === t.id}
              onPress={() => {
                if (resume.template !== t.id && !busy) onSwitchTemplate(t.id);
              }}
            />
          ))}
        </Row>
        {resume.template_info ? <Muted>{resume.template_info.description}</Muted> : null}
      </Card>

      <Card>
        <Heading>Export</Heading>
        <Muted>Exports contain only resume content — no scores, suggestions, evidence notes or review comments.</Muted>
        <Row>
          <Chip label="PDF" active={exportFormat === "pdf"} onPress={() => setExportFormat("pdf")} />
          <Chip label="DOCX" active={exportFormat === "docx"} onPress={() => setExportFormat("docx")} />
        </Row>
        <Text style={styles.smallLabel}>Template for this export</Text>
        <Row>
          <Chip label={`Resume template (${templateLabel(templates, resume.template)})`} active={exportTemplate === null} onPress={() => setExportTemplate(null)} />
          {(templates || []).map((t: any) => (
            <Chip key={t.id} label={t.name} active={exportTemplate === t.id} onPress={() => setExportTemplate(t.id)} />
          ))}
        </Row>
        <Btn title={`Export ${exportFormat.toUpperCase()}`} loading={exporting || busy} disabled={exporting || busy} onPress={() => void runExport()} />

        {latestExport ? (
          <View style={{ gap: S.sm }}>
            <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
              <Text style={styles.exportName} numberOfLines={2}>{latestExport.filename}</Text>
              <Badge label={latestExport.status === "ready" ? "Ready" : latestExport.status} tone={latestExport.status === "ready" ? "success" : "warning"} />
            </Row>
            <Muted>
              {latestExport.format?.toUpperCase()} · {latestExport.template} · {fmtDate(latestExport.created_at, true)}
            </Muted>
            <Btn title={downloading === latestExport.id ? "Downloading…" : "Download / Share latest export"} small onPress={() => handleDownload(latestExport)} />
            {ats && Object.keys(ats).length > 0 ? (
              <View style={styles.atsBox}>
                <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
                  <Text style={styles.smallLabel}>ATS check</Text>
                  <Badge
                    label={ats.status === "passed" ? "Passed" : ats.status === "warnings" ? `${ats.warnings} warning(s)` : ats.status === "failed" ? "Failed" : ats.status || "Checked"}
                    tone={atsTone(ats.status)}
                  />
                </Row>
                {ats.summary ? <Muted>{ats.summary}</Muted> : null}
                {(ats.checks || []).map((c: any) => (
                  <View key={c.id} style={{ gap: 2 }}>
                    <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                      <Text style={styles.checkLabel}>{c.label}</Text>
                      <Badge label={c.status === "pass" ? "Pass" : c.status === "warn" ? "Warning" : "Fail"} tone={checkTone(c.status === "warn" ? "partial" : c.status)} />
                    </Row>
                    {c.detail ? <Muted>{c.detail}</Muted> : null}
                  </View>
                ))}
                {ats.extracted_chars !== undefined ? (
                  <Muted>Read back {ats.extracted_chars} characters · {ats.pages} page(s)</Muted>
                ) : null}
              </View>
            ) : null}
            {latestExport.status !== "ready" && latestExport.error ? <Banner tone="danger" text={latestExport.error} /> : null}
          </View>
        ) : null}

        {exports && exports.length > 1 ? (
          <View style={{ gap: S.xs }}>
            <Text style={styles.smallLabel}>Export history</Text>
            {exports.slice(1, 8).map((rec: any) => (
              <Row key={rec.id} wrap={false} style={{ justifyContent: "space-between" }}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.historyName} numberOfLines={1}>{rec.filename}</Text>
                  <Muted>{rec.format?.toUpperCase()} · {fmtDate(rec.created_at, true)} · {rec.status}</Muted>
                </View>
                {rec.status === "ready" ? (
                  <Btn title="Download" variant="secondary" small onPress={() => handleDownload(rec)} />
                ) : null}
              </Row>
            ))}
          </View>
        ) : null}
        <Muted>Show this file to someone who knows your work, and check it carefully before you send it to employers.</Muted>
      </Card>

      <Card>
        <Heading>Versions</Heading>
        {(!versions || versions.length === 0) ? <Muted>No saved versions yet.</Muted> : null}
        {(versions || []).map((v: any) => (
          <Row key={v.id} wrap={false} style={{ justifyContent: "space-between" }}>
            <View style={{ flex: 1 }}>
              <Text style={styles.historyName}>{v.label || "Version"}</Text>
              <Muted>Revision {v.revision} · {templateLabel(templates, v.template)} · {fmtDate(v.at, true)}</Muted>
            </View>
            {v.revision !== resume.revision ? (
              <Btn title="Restore" variant="secondary" small disabled={busy} onPress={() => onRestoreVersion(v.id)} />
            ) : (
              <Badge label="Current" tone="success" />
            )}
          </Row>
        ))}
        <Muted>Undo and redo cover your latest manual edits. Restoring a version saves the current content as a previous version first.</Muted>
      </Card>
    </View>
  );
}

const styles = StyleSheet.create({
  checkRow: { gap: 3, paddingTop: S.sm, borderTopWidth: 1, borderTopColor: C.border },
  checkLabel: { fontSize: 13, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
  jmSummary: { fontSize: 15, fontWeight: "700", color: C.ink },
  smallLabel: { fontSize: 11, fontWeight: "700", color: C.muted, textTransform: "uppercase", letterSpacing: 0.4 },
  reqCard: { borderWidth: 1, borderColor: C.border, borderRadius: R.md, padding: S.md, gap: S.sm, backgroundColor: C.surfaceAlt },
  reqTitle: { fontSize: 14, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
  evidence: { fontSize: 12, color: C.inkSoft, lineHeight: 17 },
  suggestion: { borderTopWidth: 1, borderTopColor: C.border, paddingTop: S.sm, gap: S.xs },
  suggestionTitle: { fontSize: 14, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
  exportName: { fontSize: 13, fontWeight: "700", color: C.ink, flex: 1, paddingRight: S.sm },
  historyName: { fontSize: 13, fontWeight: "600", color: C.inkSoft },
  atsBox: { borderWidth: 1, borderColor: C.border, borderRadius: R.md, padding: S.md, gap: S.xs, backgroundColor: C.surfaceAlt },
});
