import { useLocalSearchParams, useRouter } from "expo-router";
import { useState } from "react";

import { AuthCard } from "@/components/AuthCard";
import { Banner, Btn, Field, Screen } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { AuthPayload, useAuth } from "@/lib/auth";
import { replace } from "@/lib/format";

export default function ResetPasswordScreen() {
  const params = useLocalSearchParams<{ token?: string }>();
  const router = useRouter();
  const { applyAuth } = useAuth();
  const [token, setToken] = useState(typeof params.token === "string" ? params.token : "");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setError(null);
    if (!token.trim()) {
      setError("Paste the reset token from your reset link.");
      return;
    }
    if (password.length < 8) {
      setError("Use a new password with at least 8 characters.");
      return;
    }
    if (password !== confirm) {
      setError("The passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      const payload = await api.post<AuthPayload>("/api/auth/reset-password", { token: token.trim(), new_password: password }, { auth: false });
      await applyAuth(payload);
      replace(router, "/");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen>
      <AuthCard title="Set a new password" subtitle="Choose a new password for your account. This signs out other sessions.">
        {error ? <Banner tone="danger" text={error} /> : null}
        <Field label="Reset token" value={token} onChangeText={setToken} placeholder="Paste your reset token" />
        <Field label="New password" value={password} onChangeText={setPassword} placeholder="At least 8 characters" secureTextEntry />
        <Field label="Confirm new password" value={confirm} onChangeText={setConfirm} placeholder="Repeat the new password" secureTextEntry onSubmitEditing={submit} />
        <Btn title="Reset password" onPress={submit} loading={busy} />
        <Btn title="Back to sign in" variant="ghost" small onPress={() => replace(router, "/login")} />
      </AuthCard>
    </Screen>
  );
}
