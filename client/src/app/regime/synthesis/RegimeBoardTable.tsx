"use client";

// S2 국면 보드(md 이상) — 질문별로 묶은 모델 행. 행을 누르면 모델 상세로 간다.
import React, { Fragment, useMemo } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ColumnDef, flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table";
import type { BoardRow, QuestionScaleJson, RegimeQuestion, RegimeRegionParam } from "@/state/api";
import { decisionDay } from "@/lib/regimeScale.mjs";
import {
  CADENCE_KO,
  HORIZON_KO,
  LagRuleNote,
  ResultBadge,
  StateChip,
  UnitStatusBadge,
  decisionTime,
  formatScore,
  modelHref,
  questionLabel,
} from "./parts";

interface RegimeBoardTableProps {
  rows: BoardRow[];
  scales: Partial<Record<RegimeQuestion, QuestionScaleJson>>;
  region: RegimeRegionParam;
}

export default function RegimeBoardTable({ rows, scales, region }: RegimeBoardTableProps) {
  const router = useRouter();

  const columns = useMemo<ColumnDef<BoardRow>[]>(
    () => [
      {
        id: "model",
        header: "모델",
        cell: ({ row }) => (
          <div className="min-w-[10rem] max-w-[15rem] whitespace-normal">
            <Link
              prefetch={false}
              href={modelHref(row.original.model_id, region)}
              className="font-medium text-ink underline-offset-4 hover:text-primary-300 hover:underline"
            >
              {row.original.name_ko}
            </Link>
          </div>
        ),
      },
      {
        id: "horizon",
        header: "성격",
        cell: ({ row }) => (
          <div className="leading-5">
            <p className="text-ink-secondary">{HORIZON_KO[row.original.horizon] ?? row.original.horizon}</p>
            <p className="text-xs text-ink-muted">
              {CADENCE_KO[row.original.cadence] ?? row.original.cadence} 판정
            </p>
          </div>
        ),
      },
      {
        id: "state",
        header: "현재 국면",
        cell: ({ row }) => {
          const r = row.original;
          const lagRule = r.vintage_quality === "lag_rule";
          return (
            <div className="flex flex-col items-start gap-1">
              <StateChip
                question={r.question}
                scale={scales[r.question]}
                scaleValue={r.state?.scale_value}
                symbol={r.state?.symbol}
                label={r.state?.label_ko}
                hatched={lagRule}
              />
              {lagRule && <LagRuleNote />}
              {r.last_change?.decision_date && (
                <span className="num text-xs text-ink-muted">
                  {decisionDay(r.last_change.decision_date)}부터
                </span>
              )}
            </div>
          );
        },
      },
      {
        id: "score",
        header: "점수",
        cell: ({ row }) => {
          const score = row.original.score;
          if (!score) return <span className="text-ink-muted">—</span>;
          return (
            <div className="leading-5">
              <p className="num text-ink">{formatScore(score)}</p>
              <p className="max-w-[11rem] whitespace-normal text-xs text-ink-muted">{score.label_ko}</p>
            </div>
          );
        },
      },
      {
        id: "decision",
        header: "판정일·참조",
        cell: ({ row }) => {
          const r = row.original;
          return (
            <div className="flex flex-col items-start gap-1 leading-5">
              <p className="num text-ink">
                {decisionDay(r.decision_date)}{" "}
                <span className="text-xs text-ink-muted">{decisionTime(r.decision_date)}</span>
              </p>
              <p className="num text-xs text-ink-muted">참조 {r.ref_period}</p>
              <UnitStatusBadge status={r.unit_status} />
            </div>
          );
        },
      },
      {
        id: "result",
        header: "과거 성적",
        cell: ({ row }) => <ResultBadge badge={row.original.badge} />,
      },
      {
        id: "grade",
        header: "등급",
        cell: ({ row }) => (
          <span className="whitespace-nowrap">
            <span className="num text-ink-secondary">{row.original.fidelity}</span>{" "}
            <span className="text-xs text-ink-muted">{row.original.evidence}</span>
          </span>
        ),
      },
    ],
    [region, scales],
  );

  const table = useReactTable({ data: rows, columns, getCoreRowModel: getCoreRowModel() });
  const visibleColumns = table.getVisibleLeafColumns().length;
  const perQuestion = rows.reduce<Record<string, number>>((acc, row) => {
    acc[row.question] = (acc[row.question] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <div className="-mx-5 overflow-x-auto md:-mx-6">
      <table className="w-full min-w-[56rem] text-sm">
        <caption className="sr-only">질문별 국면 모델의 마지막 실시간 판정</caption>
        <thead>
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id} className="table-header">
              {group.headers.map((header) => (
                <th
                  key={header.id}
                  scope="col"
                  className="whitespace-nowrap px-4 py-3 text-left first:pl-5 md:first:pl-6"
                >
                  {flexRender(header.column.columnDef.header, header.getContext())}
                </th>
              ))}
            </tr>
          ))}
        </thead>
        <tbody>
          {table.getRowModel().rows.map((row, index, all) => {
            const question = row.original.question;
            const opensGroup = index === 0 || all[index - 1].original.question !== question;
            const href = modelHref(row.original.model_id, region);
            return (
              <Fragment key={row.id}>
                {opensGroup && (
                  <tr>
                    <th
                      colSpan={visibleColumns}
                      scope="colgroup"
                      className="border-b border-edge px-5 pb-2 pt-5 text-left text-xs font-semibold text-ink-secondary md:px-6"
                    >
                      {questionLabel(question)}
                      <span className="ml-1 font-normal text-ink-muted">· {perQuestion[question]}개</span>
                    </th>
                  </tr>
                )}
                <tr
                  className="table-row cursor-pointer"
                  onClick={(event) => {
                    // 링크 자체를 누른 경우는 링크가 이동한다.
                    if ((event.target as HTMLElement).closest("a")) return;
                    router.push(href);
                  }}
                >
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id} className="table-cell align-top first:pl-5 md:first:pl-6">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
