export function sectionsOf(resume: any): any[] {
  const sections = resume?.content?.sections;
  return Array.isArray(sections) ? sections : [];
}

export function sectionByType(resume: any, type: string): any | null {
  return sectionsOf(resume).find((s) => s && s.type === type) || null;
}

export function pendingFromChat(chat: any[]): any[] {
  const out: any[] = [];
  for (const msg of chat || []) {
    for (const prop of msg?.proposals || []) {
      if (prop && prop.status === "pending" && prop.edit_id) out.push({ ...prop, message_id: msg.id });
    }
  }
  return out;
}

export const SECTION_TYPE_LABELS: Record<string, string> = {
  summary: "Summary",
  experience: "Experience",
  projects: "Projects",
  education: "Education",
  skills: "Skills",
  certifications: "Certifications",
  achievements: "Achievements",
  additional: "Additional Information",
};

export const SELECTION_KINDS: { type: string; singular: string; sectionType: string; collection: string; label: string; idPrefix: string }[] = [
  { type: "experience", singular: "experience", sectionType: "experience", collection: "experience", label: "Experience", idPrefix: "exp_" },
  { type: "projects", singular: "project", sectionType: "projects", collection: "projects", label: "Projects", idPrefix: "prj_" },
  { type: "education", singular: "education", sectionType: "education", collection: "education", label: "Education", idPrefix: "edu_" },
  { type: "certifications", singular: "certification", sectionType: "certifications", collection: "certifications", label: "Certifications", idPrefix: "crt_" },
  { type: "achievements", singular: "achievement", sectionType: "achievements", collection: "achievements", label: "Achievements", idPrefix: "ach_" },
];

export function entrySummary(entry: any): string {
  if (!entry) return "";
  if (entry.name) return entry.name;
  if (entry.title && entry.company) return `${entry.title} — ${entry.company}`;
  if (entry.company) return entry.company;
  if (entry.institution) return [entry.degree, entry.institution].filter(Boolean).join(" — ") || entry.institution;
  return entry.text || "Untitled";
}

export function skillInItems(items: any[], name: string): boolean {
  const target = String(name || "").trim().toLowerCase();
  if (!target) return false;
  return (items || []).some((i) => typeof i === "string" && i.trim().toLowerCase() === target);
}

export function proposalKindLabel(kind: string): string {
  if (kind === "template") return "Template change";
  if (kind === "ops") return "Resume edit";
  if (kind === "regenerate_section") return "Section rewrite";
  return kind || "Suggestion";
}
