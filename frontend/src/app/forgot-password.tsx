import { useRouter } from "expo-router";
import { useState } from "react";
import { Text } from "react-native";

import { AuthCard } from "@/components/AuthCard";
import { Banner, Btn, Field, Screen } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import { go, replace } from "@/lib/format";

export default function ForgotPasswordScreen() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [token, setToken] = useState<string | null>(null);

  async function submit() {
    setError(null);
    setMessage(null);
    setToken(null);
    if (!email.trim()) {
      setError("Enter the email address for your account.");
      return;
    }
    setBusy(true);
    try {
      const res = await api.post("/api/auth/forgot-password", { email: email.trim() }, { auth: false });
      setMessage(res.message || "If an account exists for that email, a password reset link has been created.");
      setToken(res.reset_token || null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen>
      <AuthCard title="Forgot password" subtitle="Request a reset link for the email linked to your account.">
        {error ? <Banner tone="danger" text={error} /> : null}
        {message ? <Banner tone="success" text={message} /> : null}
        {token ? (
          <Banner tone="info" text={`This server is running in local mode, so the reset token is shown here:\n${token}`}>
            <Btn title="Continue to reset password" small onPress={() => go(router, `/reset-password?token=${encodeURIComponent(token)}`)} />
          </Banner>
        ) : null}
        <Field label="Email" value={email} onChangeText={setEmail} placeholder="you@example.com" keyboardType="email-address" autoComplete="email" textContentType="emailAddress" onSubmitEditing={submit} />
        <Btn title="Send reset link" onPress={submit} loading={busy} />
        <Text style={{ color: "#64748B", fontSize: 13 }}>Remembered it?</Text>
        <Btn title="Back to sign in" variant="ghost" small onPress={() => replace(router, "/login")} />
      </AuthCard>
    </Screen>
  );
}
