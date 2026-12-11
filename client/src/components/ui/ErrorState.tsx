import React from "react";
import { CircleX } from "lucide-react";

interface ErrorStateProps {
  message: string;
  onRetry?: () => void;
}

/** Card-friendly error block with optional retry action: the bad status, as a ✕ icon and words. */
const ErrorState: React.FC<ErrorStateProps> = ({ message, onRetry }) => {
  return (
    <div role="alert" className="flex flex-col items-center justify-center py-16 text-center">
      <div
        className="w-16 h-16 rounded-full flex items-center justify-center mb-4"
        style={{
          backgroundColor: "color-mix(in srgb, var(--status-bad) 10%, transparent)",
        }}
      >
        <CircleX aria-hidden className="w-8 h-8 text-status-bad" strokeWidth={1.75} />
      </div>
      <p className="mb-2 break-keep text-section font-medium text-status-bad">{message}</p>
      <p className="mb-4 break-keep text-body text-ink-muted">
        데이터 연결 상태를 확인한 뒤 다시 시도해 주세요.
      </p>
      {onRetry && (
        <button type="button" onClick={onRetry} className="btn-secondary">
          다시 시도
        </button>
      )}
    </div>
  );
};

export default ErrorState;
