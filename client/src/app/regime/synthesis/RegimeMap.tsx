"use client";

// S3 국면 지도 — 행 = 모델, 열 = 월(월말 상태). 칸은 척도 강도(또는 사분면 색) + 기호(칸이 12px 이상일 때).
// 공식 침체와 약세장은 열 배경 음영이고, 맨 위 두 줄이 그 구간을 이름과 함께 보인다. 열 클릭(시간 여행)은 P2다.
import React, { useEffect, useMemo, useRef, useState } from "react";
import type {
  QuestionScaleJson,
  RegimeMap as RegimeMapData,
  RegimeQuestion,
  RegimeRegionParam,
  Span,
} from "@/state/api";
import { isAvailable, useFetchRegimesMapQuery } from "@/state/api";
import Card from "@/components/ui/Card";
import InfoTip from "@/components/ui/InfoTip";
import LoadingState from "@/components/ui/LoadingState";
import ErrorState from "@/components/ui/ErrorState";
import EmptyState from "@/components/ui/EmptyState";
import { StateChip, questionLabel, stateLook } from "./parts";

const MIN_CELL = 2; // 이보다 좁아지면 지도 안에서 가로로 민다
const MAX_CELL = 24;
const SYMBOL_MIN = 14; // 칸이 이만큼 넓을 때만 기호를 적는다(12px 기호가 칸 안에 들게)
const AXIS_H = 16;
const BAND_H = 10;
const BAND_GAP = 3;
const BLOCK_GAP = 8;
const ROW_H = 16;
const ROW_GAP = 4;

// 순서가 없는 척도(주식–채권·위험선호)의 칸 — 강도 없이 중립색에 기호로 가른다.
const NEUTRAL_CELL = "rgb(var(--text-secondary-rgb) / 0.45)";
// 사후 연표 음영 — 상태 색(단일 색상 강도)과 겹치지 않는 중립·하늘색. 맨 위 줄은 진하게, 열 배경은 옅게.
const SHADES = {
  recession: { band: "rgb(var(--text-secondary-rgb) / 0.6)", column: "rgb(var(--text-secondary-rgb) / 0.1)" },
  bear: { band: "rgb(var(--secondary-rgb) / 0.6)", column: "rgb(var(--secondary-rgb) / 0.1)" },
} as const;

const RECESSION_SOURCE: Record<RegimeRegionParam, string> = {
  us: "NBER 기준일",
  kr: "국가데이터처 기준순환일의 수축 구간",
};

/** 값이 없는 달이 이어지는 구간과 같은 값끼리 이어진 구간을 찾는 데 쓰는 (첫 열, 끝 열) 목록. */
type Run = [number, number];

function nullRuns(values: (string | null)[], length: number): Run[] {
  const runs: Run[] = [];
  let start = -1;
  for (let i = 0; i <= length; i += 1) {
    const empty = i < length && (values[i] ?? null) === null;
    if (empty && start < 0) start = i;
    if (!empty && start >= 0) {
      runs.push([start, i - 1]);
      start = -1;
    }
  }
  return runs;
}

/** 사후 연표 구간 → 지도 열 구간. 지도 밖은 자르고, 진행 중(end null)이면 마지막 달까지다. */
function spanRuns(spans: Span[], months: string[]): { run: Run; span: Span }[] {
  const last = months[months.length - 1];
  const out: { run: Run; span: Span }[] = [];
  for (const span of spans) {
    if (!span?.start) continue;
    const start = String(span.start).slice(0, 7);
    const end = span.end ? String(span.end).slice(0, 7) : last;
    let first = -1;
    let final = -1;
    months.forEach((month, i) => {
      if (month >= start && month <= end) {
        if (first < 0) first = i;
        final = i;
      }
    });
    if (first >= 0) out.push({ run: [first, final], span });
  }
  return out;
}

function spanTitle(label: string, span: Span): string {
  return `${label} ${span.start}~${span.end ?? "진행 중"}`;
}

/** 좁은 화면의 행 이름 — 끝의 괄호 설명을 뺀다(전체 이름은 title에 남는다). */
function shortName(name: string): string {
  return name.replace(/\s*\([^()]*\)\s*$/, "") || name;
}

/** 요소의 안쪽 폭(px). 크기가 바뀌면 다시 잰다. */
function useElementWidth(ref: React.RefObject<HTMLDivElement | null>): number {
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const element = ref.current;
    if (!element) return;
    const update = () => setWidth(element.clientWidth);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, [ref]);
  return width;
}

/** 연도 눈금 — 1월 열에, 글자가 겹치지 않는 간격(1·2·5·10·20년)으로. 오른쪽 끝에 잘리는 눈금은 뺀다. */
function yearTicks(months: string[], cell: number): { index: number; label: string }[] {
  const perYear = cell * 12;
  const step = [1, 2, 5, 10, 20].find((years) => years * perYear >= 44) ?? 50;
  const width = cell * months.length;
  const ticks = months
    .map((month, index) => ({ month, index }))
    .filter(({ month, index }) =>
      month.endsWith("-01") && Number(month.slice(0, 4)) % step === 0 && index * cell + 32 <= width,
    )
    .map(({ month, index }) => ({ index, label: month.slice(0, 4) }));
  return ticks.length > 0 ? ticks : [{ index: 0, label: months[0] }];
}

interface MapGridProps {
  map: RegimeMapData;
  question: RegimeQuestion;
  scale: QuestionScaleJson | undefined;
  region: RegimeRegionParam;
}

function MapGrid({ map, question, scale, region }: MapGridProps) {
  const months = useMemo(() => (Array.isArray(map.months) ? map.months : []), [map.months]);
  const models = Array.isArray(map.models) ? map.models : [];
  const shading = map.shading ?? ({} as Partial<RegimeMapData["shading"]>);
  const bearKnown = shading.bear_markets_available === true;
  const recessions = useMemo(() => spanRuns(shading.recessions ?? [], months), [shading.recessions, months]);
  const bears = useMemo(
    () => (bearKnown ? spanRuns(shading.bear_markets ?? [], months) : []),
    [bearKnown, shading.bear_markets, months],
  );

  const scrollRef = useRef<HTMLDivElement>(null);
  const width = useElementWidth(scrollRef);
  const count = months.length;
  const cell = width > 0 ? Math.min(MAX_CELL, Math.max(MIN_CELL, width / count)) : 0;
  const gridWidth = cell * count;
  const scrolls = gridWidth > width + 1;

  const bands = [
    { key: "recession", label: "공식 침체", runs: recessions, shade: SHADES.recession },
    ...(bearKnown ? [{ key: "bear", label: "약세장", runs: bears, shade: SHADES.bear }] : []),
  ];
  const bandsHeight = bands.length * (BAND_H + BAND_GAP);
  const rowsTop = AXIS_H + bandsHeight + BLOCK_GAP;
  const height = rowsTop + models.length * (ROW_H + ROW_GAP) - ROW_GAP;
  const gap = cell >= 8 ? 1 : 0;
  const showSymbols = cell >= SYMBOL_MIN;

  // 가장 최근 달(오른쪽 끝)이 먼저 보이게 한다.
  useEffect(() => {
    const element = scrollRef.current;
    if (element) element.scrollLeft = element.scrollWidth;
  }, [gridWidth, question]);

  const looks = useMemo(() => {
    const byCode = new Map<string, ReturnType<typeof stateLook>>();
    for (const level of scale?.levels ?? []) byCode.set(level.code, stateLook(question, scale, level.code));
    return byCode;
  }, [question, scale]);
  const lookOf = (code: string) => looks.get(code) ?? stateLook(question, scale, code);

  const first = months[0];
  const last = months[count - 1];

  return (
    <div className="flex flex-col gap-3">
      <p className="num text-meta text-ink-muted">
        월말 상태 · {first}~{last} · 모델 {models.length}개
      </p>
      <div className="flex min-w-0 items-start gap-3">
        <div className="w-28 shrink-0 sm:w-44 lg:w-56" style={{ paddingTop: AXIS_H }}>
          {bands.map((band) => (
            <div
              key={band.key}
              className="flex items-center text-meta leading-none text-ink-muted"
              style={{ height: BAND_H, marginBottom: BAND_GAP }}
            >
              {band.label}
            </div>
          ))}
          <div style={{ height: BLOCK_GAP }} />
          {models.map((model) => {
            const empty = !(model.values ?? []).some((value) => value != null);
            return (
              <div
                key={model.model_id}
                className={`truncate text-meta leading-4 ${empty ? "text-ink-muted" : "text-ink-secondary"}`}
                style={{ height: ROW_H, marginBottom: ROW_GAP }}
                title={empty ? `${model.name_ko} — 이 지도에 월말 상태가 없습니다` : model.name_ko}
              >
                <span className="sm:hidden">{shortName(model.name_ko)}</span>
                <span className="hidden sm:inline">{model.name_ko}</span>
              </div>
            );
          })}
        </div>
        <div
          ref={scrollRef}
          className="min-w-0 flex-1 overflow-x-auto"
          data-pull-refresh-ignore
          style={{ minHeight: height }}
        >
          {cell > 0 && (
            <svg
              width={gridWidth}
              height={height}
              role="img"
              aria-label={`${questionLabel(question)} 국면 지도, ${first}~${last}, 모델 ${models.length}개`}
              className="block"
            >
              {/* 열 배경 음영(공식 침체·약세장)과 연도 눈금 */}
              {bands.map((band) =>
                band.runs.map(({ run: [a, b], span }) => (
                  <rect
                    key={`${band.key}-col-${a}`}
                    x={a * cell}
                    y={AXIS_H}
                    width={(b - a + 1) * cell}
                    height={height - AXIS_H}
                    fill={band.shade.column}
                    shapeRendering="crispEdges"
                  >
                    <title>{spanTitle(band.label, span)}</title>
                  </rect>
                )),
              )}
              {yearTicks(months, cell).map((tick) => (
                <g key={`tick-${tick.index}`}>
                  <line
                    x1={tick.index * cell}
                    x2={tick.index * cell}
                    y1={AXIS_H - 3}
                    y2={height}
                    stroke="var(--grid-line)"
                    shapeRendering="crispEdges"
                  />
                  <text
                    x={tick.index * cell + 2}
                    y={AXIS_H - 6}
                    fontSize={12}
                    fill="var(--text-muted)"
                    className="num"
                  >
                    {tick.label}
                  </text>
                </g>
              ))}
              {/* 맨 위 줄: 사후 연표 구간 */}
              {bands.map((band, bandIndex) =>
                band.runs.map(({ run: [a, b], span }) => (
                  <rect
                    key={`${band.key}-band-${a}`}
                    x={a * cell}
                    y={AXIS_H + bandIndex * (BAND_H + BAND_GAP)}
                    width={(b - a + 1) * cell}
                    height={BAND_H}
                    rx={2}
                    fill={band.shade.band}
                  >
                    <title>{spanTitle(band.label, span)}</title>
                  </rect>
                )),
              )}
              {/* 모델 행 */}
              {models.map((model, rowIndex) => {
                const y = rowsTop + rowIndex * (ROW_H + ROW_GAP);
                const values = model.values ?? [];
                return (
                  <g key={model.model_id}>
                    {nullRuns(values, count).map(([a, b]) => (
                      <line
                        key={`empty-${a}`}
                        x1={a * cell}
                        x2={(b + 1) * cell}
                        y1={y + ROW_H / 2}
                        y2={y + ROW_H / 2}
                        stroke="var(--border-strong)"
                        strokeDasharray="2 3"
                      />
                    ))}
                    {values.map((value, i) => {
                      if (value == null || i >= count) return null;
                      const look = lookOf(value);
                      const x = i * cell;
                      return (
                        <React.Fragment key={i}>
                          <rect
                            x={x}
                            y={y}
                            width={Math.max(cell - gap, 1)}
                            height={ROW_H}
                            className={look.className || undefined}
                            fill={look.className ? undefined : look.tint ?? NEUTRAL_CELL}
                            shapeRendering="crispEdges"
                          >
                            <title>{`${model.name_ko} ${months[i]} ${look.label || value}`}</title>
                          </rect>
                          {showSymbols && look.symbol && (
                            <text
                              x={x + (cell - gap) / 2}
                              y={y + ROW_H / 2}
                              textAnchor="middle"
                              dominantBaseline="central"
                              fontSize={12}
                              fill={look.level === 2 ? "var(--surface)" : "var(--text-primary)"}
                              pointerEvents="none"
                            >
                              {look.symbol}
                            </text>
                          )}
                        </React.Fragment>
                      );
                    })}
                  </g>
                );
              })}
            </svg>
          )}
        </div>
      </div>
      {scrolls && <p className="text-meta text-ink-muted">지도를 옆으로 밀면 이전 달이 보입니다.</p>}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-meta text-ink-secondary">
        {(scale?.levels ?? []).map((level) => (
          <StateChip key={level.code} question={question} scale={scale} scaleValue={level.code} />
        ))}
        <span className="inline-flex items-center gap-1.5">
          <svg width="18" height="6" aria-hidden>
            <line x1="0" x2="18" y1="3" y2="3" stroke="var(--border-strong)" strokeDasharray="2 3" />
          </svg>
          상태 없음
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span aria-hidden className="h-2.5 w-4 rounded-sm" style={{ backgroundColor: SHADES.recession.band }} />
          공식 침체 ({RECESSION_SOURCE[region]})
        </span>
        {bearKnown && (
          <span className="inline-flex items-center gap-1.5">
            <span aria-hidden className="h-2.5 w-4 rounded-sm" style={{ backgroundColor: SHADES.bear.band }} />
            약세장 (지수 기준, 사후 판정)
          </span>
        )}
      </div>
      {!bearKnown && (
        <p className="text-meta text-ink-muted">약세장 연표를 만들 지수 자료가 없어 음영을 그리지 않았습니다</p>
      )}
    </div>
  );
}

function defaultQuestion(questions: RegimeQuestion[]): RegimeQuestion | null {
  return questions.includes("market") ? "market" : questions[0] ?? null;
}

interface RegimeMapProps {
  region: RegimeRegionParam;
  /** 보드에 있는 질문(Q1~Q6 순). */
  questions: RegimeQuestion[];
  /** 보드의 질문 척도 — 지도 응답에 척도가 없을 때 쓴다. */
  scales: Partial<Record<RegimeQuestion, QuestionScaleJson>>;
}

/** S3 국면 지도 카드 — 질문 선택과 월별 격자. */
export default function RegimeMap({ region, questions, scales }: RegimeMapProps) {
  const [picked, setPicked] = useState<RegimeQuestion | null>(null);
  const question = picked && questions.includes(picked) ? picked : defaultQuestion(questions);
  const { currentData, error, isFetching, refetch } = useFetchRegimesMapQuery(
    { region, question: question ?? "" },
    { skip: !question },
  );

  let body: React.ReactNode;
  if (!question) {
    body = <EmptyState title="지도에 그릴 질문이 없습니다" />;
  } else if (error && !isFetching) {
    body = <ErrorState message="국면 지도를 불러오지 못했습니다" onRetry={refetch} />;
  } else if (!currentData) {
    body = <LoadingState label="국면 지도를 불러오는 중…" />;
  } else if (!isAvailable<RegimeMapData>(currentData)) {
    const detail = "detail" in currentData && typeof currentData.detail === "string" ? currentData.detail : undefined;
    body = <EmptyState title="국면 지도를 아직 만들지 않았습니다" hint={detail} />;
  } else if (!Array.isArray(currentData.months) || currentData.months.length === 0) {
    body = <EmptyState title="이 질문의 월말 상태가 아직 없습니다" />;
  } else if (!Array.isArray(currentData.models) || currentData.models.length === 0) {
    body = <EmptyState title="이 질문에 그릴 모델이 없습니다" />;
  } else {
    body = (
      <MapGrid
        map={currentData}
        question={question}
        scale={currentData.scale ?? scales[question]}
        region={region}
      />
    );
  }

  return (
    <section aria-labelledby="regime-map-title">
      <Card
        headingLevel={2}
        title={
          <span className="inline-flex items-center gap-1.5">
            <span id="regime-map-title">국면 지도</span>
            <InfoTip helpKey="regime.map" />
          </span>
        }
        action={
          questions.length > 0 && (
            <div className="segmented-control" aria-label="국면 지도 질문">
              {questions.map((item) => (
                <button
                  key={item}
                  type="button"
                  aria-pressed={item === question}
                  onClick={() => setPicked(item)}
                >
                  {questionLabel(item)}
                </button>
              ))}
            </div>
          )
        }
      >
        {body}
      </Card>
    </section>
  );
}
