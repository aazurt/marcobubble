import React from 'react';

export default function TempBar({ score, color, variant = 'price' }) {
  const pct = Math.max(0, Math.min(100, Number(score ?? 0)));
  return (
    <div className={`temp-bar temp-bar-${variant}`}>
      <span className="temp-bar-dot" style={{ left: `${pct}%`, background: color }} />
    </div>
  );
}
