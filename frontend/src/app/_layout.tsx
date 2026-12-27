import { Stack, useRouter, useSegments } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { useEffect } from "react";
import { ActivityIndicator, StyleSheet, View } from "react-native";
import { SafeAreaProvider } from "react-native-safe-area-context";

import { AuthProvider, useAuth } from "@/lib/auth";
import { C } from "@/theme";

const AUTH_ROUTES = new Set(["login", "register", "forgot-password", "reset-password"]);

export default function RootLayout() {
  return (
    <SafeAreaProvider>
      <AuthProvider>
        <StatusBar style="dark" />
        <RootNavigator />
      </AuthProvider>
    </SafeAreaProvider>
  );
}

function RootNavigator() {
  const { ready, token } = useAuth();
  const segments = useSegments();
  const router = useRouter();
  const first = String(segments[0] || "");

  useEffect(() => {
    if (!ready) return;
    const inAuth = AUTH_ROUTES.has(first);
    if (!token && !inAuth) {
      router.replace("/login" as any);
    } else if (token && inAuth) {
      router.replace("/" as any);
    }
  }, [ready, token, first, router]);

  if (!ready) {
    return (
      <View style={styles.loading}>
        <ActivityIndicator color={C.primary} />
      </View>
    );
  }

  return (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: C.bg } }}>
      <Stack.Screen name="(tabs)" />
      <Stack.Screen name="login" />
      <Stack.Screen name="register" />
      <Stack.Screen name="forgot-password" />
      <Stack.Screen name="reset-password" />
      <Stack.Screen name="settings" />
      <Stack.Screen name="resume/new" />
      <Stack.Screen name="resume/[id]" />
      <Stack.Screen name="job/new" />
      <Stack.Screen name="job/[id]" />
    </Stack>
  );
}

const styles = StyleSheet.create({
  loading: { flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: C.bg },
});
