export type AppTheme = "light" | "dark";

export function resolveInitialTheme(
  documentTheme: string | null,
  storedTheme: string | null,
): AppTheme {
  if (documentTheme === "light" || documentTheme === "dark") {
    return documentTheme;
  }
  if (storedTheme === "light" || storedTheme === "dark") {
    return storedTheme;
  }
  return "light";
}
