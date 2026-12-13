import React, { useState } from 'react';
import Sparkline from './Sparkline';

function getMacroColor(score) {
  if (score >= 65) return '#10b981';
  if (score >= 35) return '#f59e0b';
  return '#ef4444';
}

function getMacroBadgeClass(status) {
  if (status === '宽松') return 'badge badge-green';
  if (status === '紧缩') return 'badge badge-red';
  return 'badge badge-amber';
}

export default function MacroPulseTab({ macroPulse, summary }) {
  const [expandedId, setExpandedId] = useState(null);

  if (!macroPulse) {
    return <div className="empty-state">暂无宏观数据</div>;
  }

  const score = Number(macroPulse.score ?? 0);
  const scoreColor = getMacroColor(score);
  const indicators = macroPulse.indicators || [];

  return (
    <div className="tab-content">
      <section className="hero-card">
        <div className="hero-top">
          <div>
            <div className="hero-label">MACRO PULSE · 宏观流动性综合分（越高越宽松）</div>
            <div className="hero-score-row">
              <span className="hero-score" style={{ color: scoreColor }}>
                {score.toFixed(1)}
              </span>
              <span className="hero-score-max">/ 100</span>
              <span className={getMacroBadgeClass(macroPulse.status)}>
                {macroPulse.status}
              </span>
            </div>
          </div>
          {macroPulse.dgs10 != null && (
            <div className="dgs10-pill">
              <span className="dgs10-label">10Y 美债名义</span>
              <span className="dgs10-val">{Number(macroPulse.dgs10).toFixed(2)}%</span>
            </div>
          )}
        </div>

        {summary?.macro_plain && (
          <p className="hero-plain-text">{summary.macro_plain}</p>
        )}

        <div className="score-bar-track">
          <div
            className="score-bar-fill"
            style={{
              width: `${Math.max(0, Math.min(100, score))}%`,
              background: scoreColor
            }}
          />
        </div>
        <div className="score-scale">
          <span>0 紧缩 (&lt;35)</span>
          <span>中性 (35–65)</span>
          <span>100 宽松 (≥65)</span>
        </div>
      </section>

      <div className="responsive-card-grid">
        {indicators.map((item) => {
          const itemColor = getMacroColor(Number(item.score ?? 50));
          const weightPct = Math.round(Number(item.weight ?? 0) * 100);
          const isOpen = expandedId === item.id;

          return (
            <article className="data-card" key={item.id}>
              <div className="card-header">
                <div className="card-title-group">
                  <h3 className="card-title">{item.name}</h3>
                  <span className="weight-tag">权重 {weightPct}%</span>
                </div>
                <div className="card-score-pill" style={{ color: itemColor }}>
                  {Number(item.score).toFixed(1)}
                </div>
              </div>

              <div className="macro-mid-row">
                <div>
                  <div className="macro-value">
                    {item.value}
                    {item.unit || ''}
                  </div>
                  <div className="card-subtitle">{item.subtitle}</div>
                </div>
                <div className="sparkline-box">
                  <Sparkline data={item.sparkline} color={itemColor} height={44} />
                </div>
              </div>

              <div className="mini-bar-track">
                <div
                  className="mini-bar-fill"
                  style={{
                    width: `${Math.max(0, Math.min(100, Number(item.score ?? 0)))}%`,
                    background: itemColor
                  }}
                />
              </div>

              {(item.plain_desc || item.how_to_read) && (
                <div className="explain-wrap">
                  <button
                    type="button"
                    className="explain-toggle"
                    onClick={() => setExpandedId(isOpen ? null : item.id)}
                  >
                    {isOpen ? '收起白话解读 ▲' : '？看不懂这个指标，点此看白话解读 ▼'}
                  </button>
                  {isOpen && (
                    <div className="explain-box">
                      {item.plain_desc && (
                        <div>
                          <strong>这是什么：</strong>
                          {item.plain_desc}
                        </div>
                      )}
                      {item.how_to_read && (
                        <div style={{ marginTop: 4 }}>
                          <strong>怎么看：</strong>
                          {item.how_to_read}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
}
