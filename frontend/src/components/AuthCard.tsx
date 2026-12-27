import { ReactNode } from "react";
import { StyleSheet, Text, View } from "react-native";

import { C, MAX_WIDTH, R, S } from "@/theme";

export function AuthCard({ title, subtitle, children, footer }: { title: string; subtitle?: string; children: ReactNode; footer?: ReactNode }) {
  return (
    <View style={styles.wrap}>
      <View style={styles.brand}>
        <Text style={styles.brandTitle}>AI Resume Builder</Text>
        <Text style={styles.brandSub}>Upload once. Generate a truthful resume for every job.</Text>
      </View>
      <View style={styles.card}>
        <Text style={styles.title}>{title}</Text>
        {subtitle ? <Text style={styles.subtitle}>{subtitle}</Text> : null}
        <View style={{ gap: S.md }}>{children}</View>
      </View>
      {footer ? <View style={styles.footer}>{footer}</View> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { width: "100%", maxWidth: 460, alignSelf: "center", gap: S.lg, paddingVertical: S.md },
  brand: { gap: 4 },
  brandTitle: { fontSize: 26, fontWeight: "800", color: C.ink, letterSpacing: -0.4 },
  brandSub: { fontSize: 14, color: C.muted, lineHeight: 20 },
  card: { backgroundColor: C.surface, borderRadius: R.lg, borderWidth: 1, borderColor: C.border, padding: S.xl, gap: S.sm },
  title: { fontSize: 20, fontWeight: "800", color: C.ink },
  subtitle: { fontSize: 13, color: C.muted, lineHeight: 19 },
  footer: { alignItems: "center", gap: S.xs },
});
