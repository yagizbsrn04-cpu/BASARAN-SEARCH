import Link from "next/link";
import { Message } from "@/components/message";
import { getPreferences } from "@/lib/preferences";

export default async function NotFound() {
  const { t } = await getPreferences();
  return (
    <main className="mx-auto max-w-[42rem] px-5 pt-16">
      <Message title={t.notFound}>
        <Link href="/" className="inline-block rounded-full bg-ink px-5 py-2.5 font-bold text-on-ink">
          {t.home}
        </Link>
      </Message>
    </main>
  );
}
