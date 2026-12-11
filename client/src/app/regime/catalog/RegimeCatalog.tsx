"use client";

// 국면 모델 카탈로그 — 구현된 모델 카드(필터 칩), 구현하지 않는 모델(설계 §7.8), 2차 자료로만 확인된 규칙(§7.9).
// 지역은 페이지의 ?region=이고 필터다(설계 §9.3) — 구현된 모델은 그 지역을 다루는 것만 보인다(머리 문장의 수는 전체).
// 질문·충실도·증거 칩은 URL이 아니라 이 컴포넌트의 상태다. 문구는 관찰형이다(설계 §9.5).
import React, { useMemo, useState } from "react";
import Link from "next/link";
import type {
  RegimeCatalog as RegimeCatalogData,
  RegimeEvidence,
  RegimeFidelity,
  RegimeModelSpecJson,
  RegimeQuestion,
  RegimeRegionParam,
} from "@/state/api";
import { isAvailable, useFetchRegimesCatalogQuery } from "@/state/api";
import Card from "@/components/ui/Card";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { decisionDay } from "@/lib/regimeScale.mjs";
import {
  CADENCE_KO,
  HORIZON_KO,
  QUESTION_ORDER,
  StateChip,
  UnitStatusBadge,
  modelHref,
  questionLabel,
} from "../synthesis/parts";

type Implemented = RegimeCatalogData["implemented"][number];

const FIDELITIES: RegimeFidelity[] = ["F1", "F2", "F3", "F4", "F5"];
/** 증거 태그 강도 — 백엔드 synthesis._evidence와 같은 순서(원문 > 원문(사본) > 2차 > 미확인). */
const EVIDENCE_ORDER: RegimeEvidence[] = ["원문", "원문(사본)", "2차", "미확인"];
const REGIONS: RegimeRegionParam[] = ["kr", "us"];
const REGION_LABEL: Record<RegimeRegionParam, string> = { kr: "한국", us: "미국" };

/** 명세 출처 가운데 가장 강한 증거 태그. 출처가 없거나 모르는 태그면 "미확인". */
export function strongestEvidence(spec: RegimeModelSpecJson | undefined): RegimeEvidence {
  const tags = new Set((spec?.sources ?? []).map((source) => source?.evidence));
  return EVIDENCE_ORDER.find((tag) => tags.has(tag)) ?? "미확인";
}

const lower = (value: unknown) => String(value ?? "").toLowerCase();

/** 모델이 다루는 지역(한국·미국 순) — 지역별 상태 목록, 없으면 명세의 지역. */
function regionsOf(entry: Implemented): RegimeRegionParam[] {
  const listed = Array.isArray(entry.regions) && entry.regions.length > 0
    ? entry.regions.map((item) => item?.region)
    : (entry.spec?.regions ?? []);
  return REGIONS.filter((code) => listed.some((value) => lower(value) === code));
}

/**
 * 카드가 여는 지역 — 판정이 있는 지역이 먼저다: 페이지 지역, 아니면 판정이 있는 다른 지역. 어디에도 판정이 없으면
 * 페이지 지역(다루면), 아니면 다루는 첫 지역이다.
 */
function linkRegion(entry: Implemented, region: RegimeRegionParam): RegimeRegionParam {
  const covered = regionsOf(entry);
  const decided = covered.filter((code) =>
    (entry.regions ?? []).some((item) => lower(item?.region) === code && item.state != null),
  );
  if (decided.includes(region)) return region;
  if (decided.length > 0) return decided[0];
  return covered.includes(region) ? region : (covered[0] ?? region);
}

interface ChipGroupProps<T extends string> {
  label: string;
  options: { value: T; text: string }[];
  selected: T | null;
  onSelect: (value: T | null) => void;
}

/** 전체 + 선택지 칩. 누른 칩을 다시 누르거나 "전체"를 누르면 해제된다. */
function ChipGroup<T extends string>({ label, options, selected, onSelect }: ChipGroupProps<T>) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap items-center gap-1.5">
      <span className="mr-1 text-meta font-medium text-ink-muted">{label}</span>
      <button type="button" className="filter-chip" aria-pressed={selected === null} onClick={() => onSelect(null)}>
        전체
      </button>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          className="filter-chip"
          aria-pressed={selected === option.value}
          onClick={() => onSelect(selected === option.value ? null : option.value)}
        >
          {option.text}
        </button>
      ))}
    </div>
  );
}

function ModelCard({ entry, region }: { entry: Implemented; region: RegimeRegionParam }) {
  const spec = entry.spec;
  const evidence = strongestEvidence(spec);
  return (
    <li>
      <Link
        prefetch={false}
        href={modelHref(spec.id, linkRegion(entry, region))}
        className="block h-full rounded-xl border border-edge bg-raised/40 p-3.5 transition-colors hover:border-edge-strong hover:bg-raised"
      >
        <span className="block font-medium leading-5 text-ink">{spec.name_ko}</span>
        <span className="mt-0.5 block text-meta leading-5 text-ink-muted">
          {spec.institution}
          {String(spec.institution).includes(String(spec.year)) ? null : (
            <>
              {" · "}
              <span className="num">{spec.year}</span>
            </>
          )}
        </span>
        <span className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-meta text-ink-muted">
          <span className="badge border border-edge bg-raised text-ink-secondary">{questionLabel(spec.question)}</span>
          <span>
            {HORIZON_KO[spec.horizon] ?? spec.horizon} · {CADENCE_KO[spec.cadence] ?? spec.cadence} 판정
          </span>
        </span>
        <span className="mt-1.5 block text-meta leading-5 text-ink-muted">
          충실도 <span className="num text-ink">{spec.fidelity}</span> · 증거 <span className="text-ink">{evidence}</span>
        </span>
        <span className="mt-2.5 flex flex-col gap-1.5 border-t border-edge pt-2.5">
          {(entry.regions ?? []).map((item) => {
            const code = String(item.region).toLowerCase() as RegimeRegionParam;
            const regionName = REGION_LABEL[code] ?? String(item.region);
            return (
              <span key={item.region} className="flex flex-wrap items-center gap-x-2 gap-y-1 text-meta leading-5">
                <span className="w-8 shrink-0 font-medium text-ink-secondary">{regionName}</span>
                {item.state ? (
                  <StateChip
                    question={spec.question}
                    scale={spec.scale}
                    scaleValue={item.state.scale_value}
                    symbol={item.state.symbol}
                    label={item.state.label_ko}
                  />
                ) : (
                  <span className="text-ink-muted">판정 없음</span>
                )}
                {item.decision_date && <span className="num text-ink-muted">판정 {decisionDay(item.decision_date)}</span>}
                <UnitStatusBadge status={item.unit_status === "ok" ? null : item.unit_status} />
              </span>
            );
          })}
        </span>
      </Link>
    </li>
  );
}

const GROUP_ORDER = ["규칙 미공개", "모형 없음", "입력 전용·유료"];

function NotImplementedTables({ rows }: { rows: RegimeCatalogData["not_implemented"] }) {
  const names = [...GROUP_ORDER, ...rows.map((row) => row.group).filter((group) => !GROUP_ORDER.includes(group))];
  const groups = [...new Set(names)]
    .map((group) => ({ group, rows: rows.filter((row) => row.group === group) }))
    .filter((item) => item.rows.length > 0);
  return (
    <div className="space-y-5">
      {groups.map(({ group, rows: items }) => (
        <div key={group}>
          <h3 className="text-sm font-semibold text-ink">
            {group} <span className="num font-normal text-ink-muted">· {items.length}개</span>
          </h3>
          <table className="mt-2 w-full table-fixed border-collapse text-left text-sm">
            <caption className="sr-only">{group} — 구현하지 않는 모델과 이유</caption>
            <colgroup>
              <col className="w-2/5 md:w-1/4" />
              <col />
            </colgroup>
            <thead>
              <tr className="border-b border-edge text-meta text-ink-muted">
                <th scope="col" className="py-1.5 pr-3 font-medium">모델</th>
                <th scope="col" className="py-1.5 font-medium">구현하지 않는 이유</th>
              </tr>
            </thead>
            <tbody>
              {items.map((row) => (
                <tr key={row.name} className="border-b border-edge align-top">
                  <th scope="row" className="break-words py-2 pr-3 font-medium leading-5 text-ink">{row.name}</th>
                  <td className="break-words py-2 leading-5 text-ink-secondary">{row.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  );
}

const SECONDARY_COLUMNS: { key: "rule" | "source_type" | "blocked"; label: string }[] = [
  { key: "rule", label: "규칙" },
  { key: "source_type", label: "출처 유형" },
  { key: "blocked", label: "막힌 것" },
];

function SecondaryOnly({ rows }: { rows: RegimeCatalogData["secondary_only"] }) {
  return (
    <>
      {/* md 이상: 표. 열이 많아 좁은 화면에서는 아래 카드 목록으로 바꾼다(문서 가로 스크롤 없음). */}
      <table className="hidden w-full table-fixed border-collapse text-left text-sm md:table">
        <caption className="sr-only">2차 자료로만 확인된 규칙</caption>
        <thead>
          <tr className="border-b border-edge text-meta text-ink-muted">
            <th scope="col" className="w-[18%] py-1.5 pr-3 font-medium">이름 · 기관</th>
            {SECONDARY_COLUMNS.map((column) => (
              <th key={column.key} scope="col" className="py-1.5 pr-3 font-medium">{column.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.name} className="border-b border-edge align-top">
              <th scope="row" className="break-words py-2 pr-3 font-medium leading-5 text-ink">
                {row.name}
                <span className="mt-0.5 block text-meta font-normal text-ink-muted">{row.institution}</span>
              </th>
              {SECONDARY_COLUMNS.map((column) => (
                <td key={column.key} className="break-words py-2 pr-3 text-meta leading-5 text-ink-secondary">
                  {row[column.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
      <ul className="space-y-3 md:hidden" aria-label="2차 자료로만 확인된 규칙">
        {rows.map((row) => (
          <li key={row.name} className="rounded-xl border border-edge bg-raised/40 p-3.5">
            <p className="break-words font-medium leading-5 text-ink">{row.name}</p>
            <p className="mt-0.5 break-words text-meta text-ink-muted">{row.institution}</p>
            <dl className="mt-2 space-y-1.5 text-meta leading-5">
              {SECONDARY_COLUMNS.map((column) => (
                <div key={column.key}>
                  <dt className="font-medium text-ink-muted">{column.label}</dt>
                  <dd className="break-words text-ink-secondary">{row[column.key]}</dd>
                </div>
              ))}
            </dl>
          </li>
        ))}
      </ul>
    </>
  );
}

function CatalogBody({ catalog, region }: { catalog: RegimeCatalogData; region: RegimeRegionParam }) {
  const implemented = useMemo(() => (Array.isArray(catalog.implemented) ? catalog.implemented : []), [catalog]);
  const notImplemented = Array.isArray(catalog.not_implemented) ? catalog.not_implemented : [];
  const secondary = Array.isArray(catalog.secondary_only) ? catalog.secondary_only : [];
  const [question, setQuestion] = useState<RegimeQuestion | null>(null);
  const [fidelity, setFidelity] = useState<RegimeFidelity | null>(null);
  const [evidence, setEvidence] = useState<RegimeEvidence | null>(null);

  // 지역 필터(페이지의 ?region=) — 그 지역을 다루는 구현 모델만. 질문 칩은 그 모델들의 질문만 두고, 다른 지역에서
  // 고른 질문이 이 지역에 없으면 고르지 않은 것으로 본다.
  const regional = useMemo(
    () => implemented.filter((entry) => entry.spec && regionsOf(entry).includes(region)),
    [implemented, region],
  );
  const questionOptions = QUESTION_ORDER.filter((code) => regional.some((entry) => entry.spec.question === code));
  const activeQuestion = question !== null && questionOptions.includes(question) ? question : null;
  const shown = regional.filter(
    (entry) =>
      (activeQuestion === null || entry.spec.question === activeQuestion) &&
      (fidelity === null || entry.spec.fidelity === fidelity) &&
      (evidence === null || strongestEvidence(entry.spec) === evidence),
  );
  const filtered = activeQuestion !== null || fidelity !== null || evidence !== null;
  const regionName = REGION_LABEL[region];

  return (
    <div className="flex flex-col gap-6">
      <p className="text-sm leading-6 text-ink-secondary">
        <span className="num">
          구현 {implemented.length}개 · 구현하지 않음 {notImplemented.length}개 · 원문 확인 전 {secondary.length}개
        </span>
      </p>

      <section aria-labelledby="catalog-implemented" className="space-y-3">
        <div>
          <h2 id="catalog-implemented" className="text-lg font-semibold">구현된 모델</h2>
          <p className="mt-1 text-meta leading-5 text-ink-muted">
            증거는 출처 가운데 가장 강한 표기입니다. 카드를 열면 규칙·입력·한계를 볼 수 있습니다.
          </p>
        </div>
        <div className="space-y-2">
          <ChipGroup
            label="질문"
            options={questionOptions.map((code) => ({ value: code, text: questionLabel(code) }))}
            selected={activeQuestion}
            onSelect={setQuestion}
          />
          <ChipGroup
            label="충실도"
            options={FIDELITIES.map((value) => ({ value, text: value }))}
            selected={fidelity}
            onSelect={setFidelity}
          />
          <ChipGroup
            label="증거"
            options={EVIDENCE_ORDER.map((value) => ({ value, text: value }))}
            selected={evidence}
            onSelect={setEvidence}
          />
        </div>
        {implemented.length > 0 && (
          <p className="text-meta text-ink-muted" role="status">
            {regionName}을 다루는 모델 <span className="num">{regional.length}개</span>
            {filtered && (
              <>
                {" "}가운데 <span className="num">{shown.length}개</span> 표시
              </>
            )}
          </p>
        )}
        {implemented.length === 0 ? (
          <Card>
            <EmptyState title="구현된 모델이 없습니다" />
          </Card>
        ) : regional.length === 0 ? (
          <Card>
            <EmptyState title={`${regionName}을 다루는 구현 모델이 없습니다`} hint="위의 지역 칩으로 다른 지역을 고를 수 있습니다." />
          </Card>
        ) : shown.length === 0 ? (
          <Card>
            <EmptyState title="조건에 맞는 모델이 없습니다" hint="칩을 눌러 조건을 풀면 다시 보입니다." />
          </Card>
        ) : (
          <ul aria-label="구현된 모델" className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
            {shown.map((entry) => (
              <ModelCard key={entry.spec.id} entry={entry} region={region} />
            ))}
          </ul>
        )}
      </section>

      <section aria-labelledby="catalog-not-implemented" className="space-y-3">
        <div>
          <h2 id="catalog-not-implemented" className="text-lg font-semibold">구현하지 않는 모델</h2>
          <p className="mt-1 text-meta leading-5 text-ink-muted">
            규칙이 공개되지 않았거나 모형이 아니거나 입력이 유료인 경우를 이유와 함께 적어 둡니다.
          </p>
        </div>
        <Card>
          {notImplemented.length === 0 ? (
            <EmptyState title="구현하지 않는 모델 목록이 비어 있습니다" />
          ) : (
            <NotImplementedTables rows={notImplemented} />
          )}
        </Card>
      </section>

      <section aria-labelledby="catalog-secondary" className="space-y-3">
        <div>
          <h2 id="catalog-secondary" className="text-lg font-semibold">2차 자료로만 확인된 규칙</h2>
          <p className="mt-1 text-meta leading-5 text-ink-muted">
            원문을 확인하기 전이라 구현하지 않았습니다. 막힌 것을 확인하면 구현 대상이 됩니다.
          </p>
        </div>
        <Card>
          {secondary.length === 0 ? (
            <EmptyState title="2차 자료로만 확인된 규칙이 없습니다" />
          ) : (
            <SecondaryOnly rows={secondary} />
          )}
        </Card>
      </section>
    </div>
  );
}

/** 국면 모델 카탈로그 — 응답이 `{}`·available:false·오류여도 화면이 깨지지 않는다. */
export default function RegimeCatalog({ region }: { region: RegimeRegionParam }) {
  const { currentData, error, isFetching, refetch } = useFetchRegimesCatalogQuery();

  if (error && !isFetching) {
    return (
      <Card>
        <ErrorState message="국면 모델 목록을 불러오지 못했습니다" onRetry={refetch} />
      </Card>
    );
  }
  if (!currentData) {
    return (
      <Card>
        <LoadingState label="국면 모델 목록을 불러오는 중…" />
      </Card>
    );
  }
  if (!isAvailable<RegimeCatalogData>(currentData)) {
    const detail =
      "detail" in currentData && typeof currentData.detail === "string" ? currentData.detail : undefined;
    return (
      <Card>
        <EmptyState title="국면 모델 목록을 아직 만들지 않았습니다" hint={detail} />
      </Card>
    );
  }
  return <CatalogBody catalog={currentData} region={region} />;
}
