"use client";

import { BellRing } from "lucide-react";

import {
  useFetchInstitutionAlertsQuery,
  useUpdateInstitutionTopicAlertMutation,
} from "@/state/api";

/** Stance-change alerts for one topic (§7.7), switched like a series' new-issue alerts. */
export default function TopicAlertButton({ topic }: { topic: string }) {
  const { data: alerts } = useFetchInstitutionAlertsQuery();
  const [update, { isLoading: saving }] = useUpdateInstitutionTopicAlertMutation();
  const following = alerts?.topics?.includes(topic) ?? false;
  return (
    <button
      type="button"
      className={`${following ? "btn-secondary" : "btn-ghost"} inline-flex shrink-0 items-center gap-1.5`}
      aria-pressed={following}
      disabled={!alerts || saving}
      onClick={() => void update({ topic, enabled: !following })}
    >
      <BellRing size={15} aria-hidden className={following ? "text-primary-300" : undefined} />
      이 주제 입장 변화 알림
      {/* The state in words; aria-pressed already tells it to screen readers. */}
      {following && (
        <span
          aria-hidden
          className="rounded-md bg-primary-500/15 px-1.5 py-0.5 text-[11px] font-semibold text-primary-300"
        >
          켜짐
        </span>
      )}
    </button>
  );
}
