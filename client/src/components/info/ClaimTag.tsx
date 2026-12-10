import React from "react";

export type ClaimKind = "사실" | "추정" | "전망" | "해석";

export interface ClaimTagProps {
  kind: ClaimKind;
  /** Whether the claim was checked against a source. Omit when it does not apply. */
  verified?: boolean;
}

const MEANING: Record<ClaimKind, string> = {
  사실: "자료에서 계산하거나 확인한 내용입니다.",
  추정: "자료로 직접 확인하지 못해 미루어 짐작한 내용입니다.",
  전망: "앞으로에 대한 예상입니다.",
  해석: "관측을 바탕으로 한 해석입니다.",
};

// The kinds differ by word and by border; colour carries no meaning here.
const BORDER: Record<ClaimKind, string> = {
  사실: "border-solid",
  추정: "border-dashed",
  전망: "border-dotted",
  해석: "border-dashed",
};

/** Device ⑤: what kind of statement the sentence next to it is. */
export default function ClaimTag({ kind, verified }: ClaimTagProps) {
  return (
    <span
      className={`inline-flex shrink-0 items-center whitespace-nowrap rounded border border-edge-strong bg-raised px-1.5 text-[10px] font-medium leading-[18px] text-ink-secondary ${BORDER[kind]}`}
      title={MEANING[kind]}
      data-claim={kind}
    >
      <span className="sr-only">주장 유형 </span>
      {kind}
      {verified !== undefined && <span className="ml-1 text-ink-muted">· {verified ? "확인" : "미확인"}</span>}
    </span>
  );
}
