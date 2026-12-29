import "server-only";
import { cookies, headers } from "next/headers";
import { dictionaries, pickLocale } from "./i18n";

export type Theme = "light" | "dark";

export async function getPreferences() {
  const [jar, incoming] = await Promise.all([cookies(), headers()]);
  const locale = pickLocale(jar.get("locale")?.value, incoming.get("accept-language"));
  const saved = jar.get("theme")?.value;
  const theme: Theme | null = saved === "light" || saved === "dark" ? saved : null;
  return { locale, theme, t: dictionaries[locale] };
}
