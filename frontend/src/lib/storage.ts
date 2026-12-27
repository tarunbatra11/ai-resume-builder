import { Platform } from "react-native";

const KEY = "ai-resume-builder.session.v1";

export type StoredSession = { token: string; user: any };

export async function loadSession(): Promise<StoredSession | null> {
  try {
    if (Platform.OS === "web") {
      const raw = globalThis.localStorage?.getItem(KEY);
      return raw ? (JSON.parse(raw) as StoredSession) : null;
    }
    const FS = await import("expo-file-system/legacy");
    if (!FS.documentDirectory) return null;
    const uri = FS.documentDirectory + "session.json";
    const info = await FS.getInfoAsync(uri);
    if (!info.exists) return null;
    return JSON.parse(await FS.readAsStringAsync(uri)) as StoredSession;
  } catch {
    return null;
  }
}

export async function saveSession(session: StoredSession): Promise<void> {
  try {
    if (Platform.OS === "web") {
      globalThis.localStorage?.setItem(KEY, JSON.stringify(session));
      return;
    }
    const FS = await import("expo-file-system/legacy");
    if (!FS.documentDirectory) return;
    await FS.writeAsStringAsync(FS.documentDirectory + "session.json", JSON.stringify(session));
  } catch {
    // Persistence is best-effort; the in-memory session keeps working.
  }
}

export async function clearSession(): Promise<void> {
  try {
    if (Platform.OS === "web") {
      globalThis.localStorage?.removeItem(KEY);
      return;
    }
    const FS = await import("expo-file-system/legacy");
    if (!FS.documentDirectory) return;
    const uri = FS.documentDirectory + "session.json";
    const info = await FS.getInfoAsync(uri);
    if (info.exists) await FS.deleteAsync(uri, { idempotent: true });
  } catch {
    // ignore
  }
}
