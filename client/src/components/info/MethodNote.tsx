import React from "react";

export interface MethodNoteProps {
  title?: string;
  defaultOpen?: boolean;
  children: React.ReactNode;
}

/** Device ⑦: definitions, sample, exclusions and scope, folded until the reader asks. */
export default function MethodNote({ title = "방법과 범위", defaultOpen = false, children }: MethodNoteProps) {
  return (
    <details open={defaultOpen} className="rounded-xl border border-edge bg-surface px-5 py-4 text-xs text-ink-secondary">
      <summary className="cursor-pointer font-medium text-ink">{title}</summary>
      <div className="mt-4 space-y-3 break-keep leading-6">{children}</div>
    </details>
  );
}
