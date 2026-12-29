import type { Failure } from "@/lib/api";
import type { Dictionary } from "@/lib/i18n";
import { Message } from "./message";

/** A plain link on purpose: it loads the page again, also if scripts have failed. */
export function Unavailable(props: { failure?: Failure; href: string; t: Dictionary }) {
  const { failure, href, t } = props;
  const busy = failure === "rate-limited";
  return (
    <Message
      title={busy ? t.tooMany : t.unavailable}
      text={busy ? t.tooManyHelp : t.unavailableHelp}
    >
      <a href={href} className="inline-block rounded-full bg-ink px-5 py-2.5 font-bold text-on-ink">
        {t.retry}
      </a>
    </Message>
  );
}
