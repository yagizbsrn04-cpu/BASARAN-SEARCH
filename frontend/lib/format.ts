import type { Dictionary, Locale } from "./i18n";
import type { Price } from "./types";

export function regionName(names: Intl.DisplayNames, code: string): string {
  try {
    return names.of(code.toUpperCase()) ?? code;
  } catch {
    return code; // not a region code
  }
}

/** "5 minutes ago". Older than a week becomes a date. */
export function relativeTime(date: Date, now: Date, locale: Locale): string {
  const minutes = Math.round((date.getTime() - now.getTime()) / 60_000);
  const words = new Intl.RelativeTimeFormat(locale, { numeric: "auto" });
  if (minutes > -60) return words.format(Math.min(minutes, 0), "minute");
  if (minutes > -24 * 60) return words.format(Math.round(minutes / 60), "hour");
  if (minutes > -7 * 24 * 60) return words.format(Math.round(minutes / (24 * 60)), "day");
  return date.toLocaleDateString(locale, { dateStyle: "medium", timeZone: "Europe/Istanbul" });
}

const COIN_NAMES: Record<string, string> = {
  BTC: "Bitcoin",
  ETH: "Ethereum",
  USDT: "Tether",
  BNB: "BNB",
  XRP: "XRP",
  SOL: "Solana",
  USDC: "USD Coin",
  DOGE: "Dogecoin",
  TRX: "TRON",
  ADA: "Cardano",
  AVAX: "Avalanche",
  LINK: "Chainlink",
};

/** Exchange rates need four decimals to show their daily movement, and so do cheap coins. */
export function formatPrice(value: number, kind: Price["kind"], locale: Locale): string {
  const digits = kind === "currency" || (kind === "crypto" && value < 10) ? 4 : 2;
  return new Intl.NumberFormat(locale, {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(value);
}

export function priceName(price: Pick<Price, "symbol" | "kind">, locale: Locale, t: Dictionary) {
  if (price.kind === "crypto") return COIN_NAMES[price.symbol] ?? price.symbol;
  if (price.kind === "metal") return t.metalNames[price.symbol] ?? price.symbol;
  const name = new Intl.DisplayNames(locale, { type: "currency" }).of(price.symbol) ?? price.symbol;
  return name.charAt(0).toLocaleUpperCase(locale) + name.slice(1);
}
