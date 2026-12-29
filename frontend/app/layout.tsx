import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { getPreferences } from "@/lib/preferences";
import "./globals.css";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getPreferences();
  return { title: "BAŞARAN SEARCH", description: t.tagline };
}

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#1a1d23" },
  ],
};

export default async function RootLayout({ children }: { children: ReactNode }) {
  const { locale, theme } = await getPreferences();
  return (
    <html lang={locale} data-theme={theme ?? undefined}>
      <body className="min-h-dvh antialiased">{children}</body>
    </html>
  );
}
