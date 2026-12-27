import { ReactNode } from "react";
import {
  ActivityIndicator,
  Modal,
  Pressable,
  RefreshControl,
  ScrollView,
  StyleProp,
  StyleSheet,
  Text,
  TextInput,
  TextInputProps,
  View,
  ViewStyle,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";

import { C, MAX_WIDTH, R, S } from "@/theme";

type ScreenProps = {
  children: ReactNode;
  scroll?: boolean;
  refreshing?: boolean;
  onRefresh?: () => void;
  style?: StyleProp<ViewStyle>;
};

export function Screen({ children, scroll = true, refreshing, onRefresh, style }: ScreenProps) {
  if (!scroll) {
    return (
      <SafeAreaView style={styles.safe} edges={["top", "left", "right"]}>
        <View style={[styles.column, style]}>{children}</View>
      </SafeAreaView>
    );
  }
  return (
    <SafeAreaView style={styles.safe} edges={["top", "left", "right"]}>
      <ScrollView
        style={styles.scroll}
        contentContainerStyle={[styles.content, style]}
        keyboardShouldPersistTaps="handled"
        refreshControl={onRefresh ? <RefreshControl refreshing={Boolean(refreshing)} onRefresh={onRefresh} tintColor={C.primary} /> : undefined}
      >
        {children}
      </ScrollView>
    </SafeAreaView>
  );
}

export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  return <View style={[styles.card, style]}>{children}</View>;
}

export function Row({ children, style, wrap = true }: { children: ReactNode; style?: StyleProp<ViewStyle>; wrap?: boolean }) {
  return <View style={[styles.row, wrap && styles.rowWrap, style]}>{children}</View>;
}

export function Title({ children }: { children: ReactNode }) {
  return <Text style={styles.title}>{children}</Text>;
}

export function Heading({ children }: { children: ReactNode }) {
  return <Text style={styles.heading}>{children}</Text>;
}

export function Subtitle({ children }: { children: ReactNode }) {
  return <Text style={styles.subtitle}>{children}</Text>;
}

export function Label({ children, style }: { children: ReactNode; style?: any }) {
  return <Text style={[styles.label, style]}>{children}</Text>;
}

export function Body({ children, style }: { children: ReactNode; style?: any }) {
  return <Text style={[styles.body, style]}>{children}</Text>;
}

export function Muted({ children, style, numberOfLines }: { children: ReactNode; style?: any; numberOfLines?: number }) {
  return <Text numberOfLines={numberOfLines} style={[styles.muted, style]}>{children}</Text>;
}

export function ErrorText({ children }: { children: ReactNode }) {
  return <Text style={styles.errorText}>{children}</Text>;
}

export function Divider() {
  return <View style={styles.divider} />;
}

type BtnProps = {
  title: string;
  onPress: () => void;
  variant?: "primary" | "secondary" | "ghost" | "danger" | "success";
  disabled?: boolean;
  loading?: boolean;
  small?: boolean;
  style?: StyleProp<ViewStyle>;
  testID?: string;
};

export function Btn({ title, onPress, variant = "primary", disabled, loading, small, style, testID }: BtnProps) {
  const isDisabled = Boolean(disabled || loading);
  const palette: Record<string, { bg: string; fg: string; border: string }> = {
    primary: { bg: C.primary, fg: "#FFFFFF", border: C.primary },
    secondary: { bg: C.surface, fg: C.ink, border: C.borderStrong },
    ghost: { bg: "transparent", fg: C.primary, border: "transparent" },
    danger: { bg: C.surface, fg: C.danger, border: "#FCA5A5" },
    success: { bg: C.success, fg: "#FFFFFF", border: C.success },
  };
  const p = palette[variant] || palette.primary;
  return (
    <Pressable
      testID={testID}
      accessibilityRole="button"
      accessibilityState={{ disabled: isDisabled, busy: Boolean(loading) }}
      disabled={isDisabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.btn,
        small && styles.btnSmall,
        { backgroundColor: p.bg, borderColor: p.border, opacity: isDisabled ? 0.5 : pressed ? 0.8 : 1 },
        style,
      ]}
    >
      {loading ? <ActivityIndicator size="small" color={p.fg} /> : null}
      <Text style={[styles.btnText, small && styles.btnTextSmall, { color: p.fg }]}>{title}</Text>
    </Pressable>
  );
}

type FieldProps = TextInputProps & {
  label?: string;
  hint?: string;
  error?: string | null;
  containerStyle?: StyleProp<ViewStyle>;
};

export function Field({ label, hint, error, multiline, containerStyle, style, ...rest }: FieldProps) {
  return (
    <View style={[styles.fieldWrap, containerStyle]}>
      {label ? <Text style={styles.fieldLabel}>{label}</Text> : null}
      <TextInput
        placeholderTextColor="#94A3B8"
        autoCapitalize="none"
        multiline={multiline}
        style={[styles.input, multiline && styles.inputMulti, error ? styles.inputError : null, style]}
        {...rest}
      />
      {hint ? <Text style={styles.hint}>{hint}</Text> : null}
      {error ? <Text style={styles.errorText}>{error}</Text> : null}
    </View>
  );
}

type ChipProps = {
  label: string;
  active?: boolean;
  onPress?: () => void;
  tone?: "default" | "primary" | "success" | "warning" | "danger";
  small?: boolean;
};

export function Chip({ label, active, onPress, tone = "default", small }: ChipProps) {
  const tones: Record<string, { bg: string; fg: string; border: string }> = {
    default: { bg: C.surfaceAlt, fg: C.inkSoft, border: C.border },
    primary: { bg: C.primarySoft, fg: C.primaryDark, border: "#BFD0FF" },
    success: { bg: C.successSoft, fg: C.success, border: "#A7E3C6" },
    warning: { bg: C.warningSoft, fg: C.warning, border: "#FDE68A" },
    danger: { bg: C.dangerSoft, fg: C.danger, border: "#FCA5A5" },
  };
  const t = active ? tones.primary : tones[tone];
  const content = (
    <Text style={[styles.chipText, small && { fontSize: 11 }, { color: t.fg }]} numberOfLines={1}>
      {label}
    </Text>
  );
  if (!onPress) {
    return <View style={[styles.chip, small && styles.chipSmall, { backgroundColor: t.bg, borderColor: t.border }]}>{content}</View>;
  }
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      style={({ pressed }) => [styles.chip, small && styles.chipSmall, { backgroundColor: t.bg, borderColor: t.border, opacity: pressed ? 0.7 : 1 }]}
    >
      {content}
    </Pressable>
  );
}

export function Badge({ label, tone = "default" }: { label: string; tone?: "default" | "primary" | "success" | "warning" | "danger" }) {
  return <Chip label={label} tone={tone} small />;
}

type BannerProps = {
  tone?: "info" | "success" | "warning" | "danger";
  text: string;
  actionLabel?: string;
  onAction?: () => void;
  children?: ReactNode;
};

export function Banner({ tone = "info", text, actionLabel, onAction, children }: BannerProps) {
  const tones: Record<string, { bg: string; border: string; fg: string }> = {
    info: { bg: C.infoSoft, border: "#BFD0FF", fg: C.primaryDark },
    success: { bg: C.successSoft, border: "#A7E3C6", fg: C.success },
    warning: { bg: C.warningSoft, border: "#FDE68A", fg: C.warning },
    danger: { bg: C.dangerSoft, border: "#FCA5A5", fg: C.danger },
  };
  const t = tones[tone];
  return (
    <View style={[styles.banner, { backgroundColor: t.bg, borderColor: t.border }]}>
      <Text style={[styles.bannerText, { color: t.fg }]}>{text}</Text>
      {children}
      {actionLabel && onAction ? <Btn title={actionLabel} onPress={onAction} variant="secondary" small style={{ alignSelf: "flex-start" }} /> : null}
    </View>
  );
}

export function Loading({ label }: { label?: string }) {
  return (
    <View style={styles.center}>
      <ActivityIndicator color={C.primary} />
      {label ? <Text style={styles.muted}>{label}</Text> : null}
    </View>
  );
}

export function EmptyState({ title, text, actionLabel, onAction }: { title: string; text?: string; actionLabel?: string; onAction?: () => void }) {
  return (
    <Card style={{ alignItems: "flex-start", gap: S.sm }}>
      <Heading>{title}</Heading>
      {text ? <Muted>{text}</Muted> : null}
      {actionLabel && onAction ? <Btn title={actionLabel} onPress={onAction} /> : null}
    </Card>
  );
}

export function ModalSheet({
  visible,
  title,
  onClose,
  children,
  footer,
}: {
  visible: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={onClose}>
      <View style={styles.modalOverlay}>
        <View style={styles.modalCard}>
          <Row wrap={false} style={{ justifyContent: "space-between", alignItems: "center" }}>
            <Text style={styles.modalTitle}>{title}</Text>
            <Btn title="Close" onPress={onClose} variant="ghost" small />
          </Row>
          <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ gap: S.md, paddingBottom: S.sm }}>
            {children}
          </ScrollView>
          {footer ? <View style={{ gap: S.sm }}>{footer}</View> : null}
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: C.bg },
  scroll: { flex: 1 },
  content: { padding: S.lg, paddingBottom: 56, gap: S.lg, width: "100%", maxWidth: MAX_WIDTH, alignSelf: "center" },
  column: { flex: 1, padding: S.lg, gap: S.lg, width: "100%", maxWidth: MAX_WIDTH, alignSelf: "center" },
  card: {
    backgroundColor: C.surface,
    borderRadius: R.lg,
    borderWidth: 1,
    borderColor: C.border,
    padding: S.lg,
    gap: S.sm,
  },
  row: { flexDirection: "row", alignItems: "center", gap: S.sm },
  rowWrap: { flexWrap: "wrap" },
  title: { fontSize: 24, fontWeight: "800", color: C.ink, letterSpacing: -0.3 },
  heading: { fontSize: 17, fontWeight: "700", color: C.ink },
  subtitle: { fontSize: 14, color: C.muted, lineHeight: 20 },
  label: { fontSize: 12, fontWeight: "700", color: C.muted, textTransform: "uppercase", letterSpacing: 0.5 },
  body: { fontSize: 14, color: C.inkSoft, lineHeight: 21 },
  muted: { fontSize: 13, color: C.muted, lineHeight: 19 },
  errorText: { fontSize: 13, color: C.danger, lineHeight: 18 },
  divider: { height: 1, backgroundColor: C.border, width: "100%", marginVertical: S.xs },
  btn: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: S.xs,
    paddingVertical: 11,
    paddingHorizontal: S.lg,
    borderRadius: R.md,
    borderWidth: 1,
  },
  btnSmall: { paddingVertical: 6, paddingHorizontal: S.md, borderRadius: R.sm },
  btnText: { fontSize: 14, fontWeight: "700" },
  btnTextSmall: { fontSize: 12 },
  fieldWrap: { gap: 5, width: "100%" },
  fieldLabel: { fontSize: 12, fontWeight: "700", color: C.inkSoft },
  input: {
    borderWidth: 1,
    borderColor: C.borderStrong,
    backgroundColor: C.surface,
    borderRadius: R.md,
    paddingHorizontal: S.md,
    paddingVertical: 10,
    fontSize: 14,
    color: C.ink,
  },
  inputMulti: { minHeight: 86, textAlignVertical: "top" },
  inputError: { borderColor: C.danger },
  hint: { fontSize: 12, color: C.muted },
  chip: {
    paddingHorizontal: S.md,
    paddingVertical: 5,
    borderRadius: R.pill,
    borderWidth: 1,
    maxWidth: "100%",
  },
  chipSmall: { paddingHorizontal: S.sm, paddingVertical: 2 },
  chipText: { fontSize: 12, fontWeight: "600" },
  banner: { borderWidth: 1, borderRadius: R.md, padding: S.md, gap: S.sm },
  bannerText: { fontSize: 13, lineHeight: 19, fontWeight: "500" },
  center: { alignItems: "center", justifyContent: "center", padding: S.xl, gap: S.sm },
  modalOverlay: { flex: 1, backgroundColor: "rgba(15,23,42,0.45)", alignItems: "center", justifyContent: "center", padding: S.lg },
  modalCard: {
    width: "100%",
    maxWidth: 560,
    maxHeight: "88%",
    backgroundColor: C.surface,
    borderRadius: R.lg,
    padding: S.lg,
    gap: S.md,
  },
  modalTitle: { fontSize: 17, fontWeight: "700", color: C.ink, flexShrink: 1 },
});
