"use client";

import { BellRing } from "lucide-react";
import StatusIcon from "@/components/info/StatusIcon";
import Link from "next/link";

import {
  useFetchInstitutionAlertsQuery,
  useUpdateInstitutionCollectionAlertMutation,
  useUpdateInstitutionOutlookAlertMutation,
} from "@/state/api";

/** Alert settings under the list's filters (ADR-0039). Every alert is off until switched on. */
export default function AlertsPanel() {
  const { data: alerts, isError } = useFetchInstitutionAlertsQuery();
  const [updateCollection, { isLoading: saving }] = useUpdateInstitutionCollectionAlertMutation();
  const [updateOutlooks, { isLoading: savingOutlooks }] = useUpdateInstitutionOutlookAlertMutation();

  return (
    <section
      className="space-y-2 border-t border-edge pt-4"
      aria-labelledby="institutions-alerts-title"
      data-testid="institutions-alerts"
    >
      <h3 id="institutions-alerts-title" className="text-meta font-medium text-ink-muted">
        알림
      </h3>
      <button
        type="button"
        className="filter-chip inline-flex items-center gap-1.5"
        aria-pressed={alerts?.collection ?? false}
        disabled={!alerts || saving}
        onClick={() => alerts && void updateCollection({ enabled: !alerts.collection })}
      >
        <BellRing size={13} aria-hidden />
        수집이 멈추면 알림
      </button>
      <button
        type="button"
        className="filter-chip inline-flex items-center gap-1.5"
        aria-pressed={alerts?.outlooks ?? false}
        disabled={!alerts || savingOutlooks}
        onClick={() => alerts && void updateOutlooks({ enabled: !alerts.outlooks })}
      >
        <BellRing size={13} aria-hidden />
        새 연간 전망이 나오면 알림
      </button>
      <p className="text-meta leading-5 text-ink-muted">
        새 호 알림 <span className="num">{alerts?.series.length ?? 0}</span>개 시리즈
        <span className="block">문서 화면에서 시리즈마다 켭니다.</span>
      </p>
      <p className="text-meta leading-5 text-ink-muted">
        입장 변화 알림 <span className="num">{alerts?.topics?.length ?? 0}</span>개 주제
        <span className="block">주제 화면에서 주제마다 켭니다.</span>
      </p>
      {alerts && !alerts.push_ready && (
        <p className="text-meta leading-5 text-ink-muted">
          이 기기에서 알림을 받으려면{" "}
          <Link href="/actions" className="text-ink underline underline-offset-4">
            알림 설정
          </Link>
          에서 먼저 켜세요.
        </p>
      )}
      {isError && (
        <p className="text-meta leading-5 text-status-warn">
          <StatusIcon level="warn" size={12} inline />
          알림 설정을 불러오지 못했습니다. 잠시 뒤 다시 열어 주세요.
        </p>
      )}
    </section>
  );
}
