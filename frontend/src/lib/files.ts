import * as DocumentPicker from "expo-document-picker";
import { Platform } from "react-native";

import { API_URL, getToken, requestBytes, resolveUrl } from "./api";

export const DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
export const PDF_MIME = "application/pdf";

export type PickedFile = { uri: string; name: string; mimeType?: string; file?: any; size?: number };

export async function pickResumeFiles(): Promise<PickedFile[]> {
  const result = await DocumentPicker.getDocumentAsync({
    type: [PDF_MIME, DOCX_MIME],
    multiple: true,
    copyToCacheDirectory: true,
  });
  if (result.canceled) return [];
  return result.assets.map((a) => ({
    uri: a.uri,
    name: a.name || "resume",
    mimeType: a.mimeType || (a.name?.toLowerCase().endsWith(".pdf") ? PDF_MIME : DOCX_MIME),
    file: (a as any).file,
    size: a.size,
  }));
}

export async function uploadResumeFiles(files: PickedFile[]): Promise<any> {
  const form = new FormData();
  for (const f of files) {
    const type = f.mimeType || (f.name.toLowerCase().endsWith(".pdf") ? PDF_MIME : DOCX_MIME);
    if (Platform.OS === "web") {
      let blob: any = f.file;
      if (!blob) {
        const res = await fetch(f.uri);
        blob = await res.blob();
      }
      form.append("files", blob, f.name);
    } else {
      form.append("files", { uri: f.uri, name: f.name, type } as any);
    }
  }
  const headers: Record<string, string> = { Accept: "application/json" };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  let res: Response;
  try {
    res = await fetch(`${API_URL}/api/uploads`, { method: "POST", headers, body: form });
  } catch {
    throw new Error(`Cannot reach the server at ${API_URL}. Check that the backend is running.`);
  }
  let payload: any = null;
  try {
    payload = await res.json();
  } catch {
    payload = null;
  }
  if (!res.ok) {
    const detail = payload && typeof payload === "object" && "detail" in payload ? payload.detail : payload;
    const message = (detail && typeof detail === "object" && detail.message) || `Upload failed (${res.status})`;
    throw new Error(message);
  }
  return payload;
}

export async function downloadExportFile(rec: { download_url: string; filename?: string; format?: string }): Promise<string> {
  const filename = rec.filename || `resume.${rec.format || "pdf"}`;
  if (Platform.OS === "web") {
    const { bytes, contentType } = await requestBytes(rec.download_url);
    const blob = new Blob([bytes], { type: contentType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    return filename;
  }
  const FS = await import("expo-file-system/legacy");
  const Sharing = await import("expo-sharing");
  const dir = FS.cacheDirectory || FS.documentDirectory;
  if (!dir) throw new Error("No file storage is available on this device.");
  const target = dir + filename.replace(/[^A-Za-z0-9._-]+/g, "_");
  const token = getToken();
  const result = await FS.downloadAsync(resolveUrl(rec.download_url), target, token ? { headers: { Authorization: `Bearer ${token}` } } : undefined);
  if (result.status < 200 || result.status >= 300) throw new Error("The exported file could not be downloaded.");
  try {
    if (await Sharing.isAvailableAsync()) {
      await Sharing.shareAsync(result.uri, { mimeType: result.mimeType || undefined, dialogTitle: "Resume export" });
    }
  } catch {
    // Sharing is optional; the file is already saved in the cache directory.
  }
  return result.uri;
}
