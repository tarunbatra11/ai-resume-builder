import { Platform } from "react-native";

export const KIND_LABELS: Record<string, string> = {
  general: "General",
  tailored: "Tailored",
  regenerated: "Regenerated",
  upload_copy: "Upload copy",
};

export const TEMPLATE_FALLBACKS: Record<string, string> = {
  ats_simple: "ATS Simple",
  classic: "Classic",
  modern: "Modern",
  professional: "Professional",
  minimal: "Minimal",
  creative: "Creative",
  executive: "Executive",
};

export const REQUIREMENT_STATUS: Record<string, string> = {
  full: "Meets",
  partial: "Partly meets",
  none: "Not yet supported",
};

export function kindLabel(kind: string): string {
  return KIND_LABELS[kind] || kind || "Resume";
}

export function templateLabel(templates: any[], id: string | null | undefined): string {
  if (!id) return "Template";
  const found = (templates || []).find((t) => t.id === id);
  return found?.name || TEMPLATE_FALLBACKS[id] || id;
}

export function fmtDate(value: string | null | undefined, withTime = false): string {
  if (!value) return "";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return String(value);
  if (withTime) {
    return d.toLocaleString(undefined, { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }
  return d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

export function fmtBytes(n: number | null | undefined): string {
  if (!n && n !== 0) return "";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}

export function scoreTone(score: number | null | undefined, status?: string): "default" | "success" | "warning" | "danger" | "primary" {
  if (status && status !== "scored") return "warning";
  if (score === null || score === undefined) return "default";
  if (score >= 80) return "success";
  if (score >= 60) return "warning";
  return "danger";
}

export function checkTone(status: string): "success" | "warning" | "danger" | "default" {
  if (status === "pass") return "success";
  if (status === "partial") return "warning";
  if (status === "fail") return "danger";
  return "default";
}

export function atsTone(status: string): "success" | "warning" | "danger" | "default" {
  if (status === "passed") return "success";
  if (status === "warnings") return "warning";
  if (status === "failed") return "danger";
  return "default";
}

export function requirementTone(status: string): "success" | "warning" | "danger" | "default" {
  if (status === "full") return "success";
  if (status === "partial") return "warning";
  if (status === "none") return "danger";
  return "default";
}

export function go(router: { push: (href: any) => void }, href: string): void {
  router.push(href as any);
}

export function replace(router: { replace: (href: any) => void }, href: string): void {
  router.replace(href as any);
}

export function back(router: { back: () => void; canGoBack?: () => boolean }): void {
  if (typeof router.canGoBack === "function" ? router.canGoBack() : true) router.back();
}

export function localId(prefix: string): string {
  return `${prefix}${Date.now().toString(36)}${Math.random().toString(36).slice(2, 7)}`;
}

export function linesToArray(text: string): string[] {
  return text
    .split("\n")
    .map((x) => x.trim())
    .filter(Boolean);
}

export function tokensToArray(text: string): string[] {
  return text
    .split(/[\n,]/)
    .map((x) => x.trim())
    .filter(Boolean);
}

export async function confirmAction(title: string, message: string): Promise<boolean> {
  if (Platform.OS === "web") {
    const w = globalThis as any;
    if (typeof w.confirm === "function") return Boolean(w.confirm(`${title}\n\n${message}`));
    return true;
  }
  try {
    const { Alert } = await import("react-native");
    return await new Promise<boolean>((resolve) => {
      Alert.alert(title, message, [
        { text: "Cancel", style: "cancel", onPress: () => resolve(false) },
        { text: "Continue", style: "destructive", onPress: () => resolve(true) },
      ]);
    });
  } catch {
    return true;
  }
}
