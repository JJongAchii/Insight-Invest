// Information components: the devices that make a number readable (design spec 2026-12-10 §6).
// Pure presentation — they take formatted values and never fetch data.
export { default as PanelHeader } from "./PanelHeader";
export type { PanelChip, PanelHeaderProps } from "./PanelHeader";
export { default as DataState } from "./DataState";
export type { DataCoverage, DataStateProps, DataStatus } from "./DataState";
export { default as KpiTile } from "./KpiTile";
export type { KpiTileProps } from "./KpiTile";
export { default as ChartFrame } from "./ChartFrame";
export type { ChartFrameProps } from "./ChartFrame";
export { default as PercentileCell, percentileTint } from "./PercentileCell";
export type { PercentileCellProps } from "./PercentileCell";
export { default as Sparkline } from "./Sparkline";
export type { SparklineProps } from "./Sparkline";
export { default as StreakBadge } from "./StreakBadge";
export type { StreakBadgeProps } from "./StreakBadge";
export { default as ClaimTag } from "./ClaimTag";
export type { ClaimKind, ClaimTagProps } from "./ClaimTag";
export { default as MethodNote } from "./MethodNote";
export type { MethodNoteProps } from "./MethodNote";
export { default as CoverageLine } from "./CoverageLine";
export { default as StatusIcon } from "./StatusIcon";
export type { StatusIconProps, StatusLevel } from "./StatusIcon";
export type { CoverageLineProps } from "./CoverageLine";
export * from "./format";
