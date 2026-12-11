import React from "react";

interface LoadingStateProps {
  label?: string;
  className?: string;
}

/** Inline, card-friendly loading indicator (not a fullscreen overlay). */
const LoadingState: React.FC<LoadingStateProps> = ({
  label = "불러오는 중…",
  className = "",
}) => {
  return (
    <div
      role="status"
      aria-live="polite"
      className={`flex flex-col items-center justify-center py-16 gap-3 ${className}`.trim()}
    >
      <div
        aria-hidden
        className="w-8 h-8 rounded-full animate-spin"
        style={{
          border: "3px solid var(--border)",
          borderTopColor: "var(--text-secondary)",
        }}
      />
      <p className="text-body text-ink-muted">{label}</p>
    </div>
  );
};

export default LoadingState;
