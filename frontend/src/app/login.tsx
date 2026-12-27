import { useRouter } from "expo-router";
import { useState } from "react";
import { Text, View } from "react-native";

import { AuthCard } from "@/components/AuthCard";
import { Banner, Btn, Field, Screen } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { go, replace } from "@/lib/format";

export default function LoginScreen() {
  const { signIn } = useAuth();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setError(null);
    if (!email.trim() || !password) {
      setError("Enter your email and password.");
      return;
    }
    setBusy(true);
    try {
      await signIn(email, password);
      replace(router, "/");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen>
      <AuthCard
        title="Sign in"
        subtitle="Continue building resumes from your career profile."
        footer={<Text style={{ color: "#64748B", fontSize: 13 }}>New here? Create an account below.</Text>}
      >
        {error ? <Banner tone="danger" text={error} /> : null}
        <Field
          label="Email"
          value={email}
          onChangeText={setEmail}
          placeholder="you@example.com"
          keyboardType="email-address"
          autoComplete="email"
          textContentType="emailAddress"
          onSubmitEditing={submit}
        />
        <Field label="Password" value={password} onChangeText={setPassword} placeholder="Your password" secureTextEntry onSubmitEditing={submit} />
        <Btn title="Sign in" onPress={submit} loading={busy} />
        <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
          <Btn title="Create account" variant="secondary" small onPress={() => go(router, "/register")} />
          <Btn title="Forgot password?" variant="ghost" small onPress={() => go(router, "/forgot-password")} />
        </View>
      </AuthCard>
    </Screen>
  );
}
