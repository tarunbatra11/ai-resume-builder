import { useRouter } from "expo-router";
import { useState } from "react";

import { AuthCard } from "@/components/AuthCard";
import { Banner, Btn, Field, Screen } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { replace } from "@/lib/format";

export default function RegisterScreen() {
  const { signUp } = useAuth();
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setError(null);
    if (!name.trim()) {
      setError("Tell us your name so it can appear on your resume.");
      return;
    }
    if (!email.trim()) {
      setError("Enter your email address.");
      return;
    }
    if (password.length < 8) {
      setError("Use a password with at least 8 characters.");
      return;
    }
    if (password !== confirm) {
      setError("The passwords do not match.");
      return;
    }
    setBusy(true);
    try {
      await signUp(name, email, password);
      replace(router, "/");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen>
      <AuthCard title="Create your account" subtitle="Your profile, uploads and resumes are stored only for your account.">
        {error ? <Banner tone="danger" text={error} /> : null}
        <Field label="Name" value={name} onChangeText={setName} placeholder="Asha Rao" autoCapitalize="words" textContentType="name" />
        <Field label="Email" value={email} onChangeText={setEmail} placeholder="you@example.com" keyboardType="email-address" autoComplete="email" textContentType="emailAddress" />
        <Field label="Password" value={password} onChangeText={setPassword} placeholder="At least 8 characters" secureTextEntry hint="At least 8 characters. Do not start or end it with spaces." />
        <Field label="Confirm password" value={confirm} onChangeText={setConfirm} placeholder="Repeat your password" secureTextEntry onSubmitEditing={submit} />
        <Btn title="Create account" onPress={submit} loading={busy} />
        <Btn title="I already have an account" variant="ghost" small onPress={() => replace(router, "/login")} />
      </AuthCard>
    </Screen>
  );
}
