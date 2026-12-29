import type { ReactNode } from "react";

export function Message(props: { title: string; text?: string; children?: ReactNode }) {
  return (
    <section className="mt-10">
      <h1 className="text-2xl font-semibold tracking-tight text-balance break-words">{props.title}</h1>
      {props.text && <p className="mt-2 max-w-prose text-faded">{props.text}</p>}
      <div className="mt-6">{props.children}</div>
    </section>
  );
}
