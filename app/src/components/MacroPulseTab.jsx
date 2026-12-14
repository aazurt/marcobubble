import React, { useState } from 'react';
import Sparkline from './Sparkline';
import TempBar from './TempBar';
import { indicatorPlain, moneyTemp } from '../utils/plain';

export default function MacroPulseTab({ macroPulse }) {
  const [expandedId, setExpandedId] = useState(null);

  if (!macroPulse) {
    return <div className="empty-state">暂无数据</div>;
  }

  const score = Number(macroPulse.score ?? 0);
  const money = moneyTemp(score);
  const indicators = macroPulse.indicators || [];

  return (
    <div className="tab-content">
      <section className="hero-card">
        <div className="hero-label">市场上的钱</div>
        <div className="hero-word" style={{ color: money.color }}>
          {money.word}
        </div>
        <TempBar score={score} color={money.color} variant="money" />
        <div className="temp-scale">
          <span>钱紧</span>
          <span>{score.toFixed(0)} 分</span>
          <span>钱松</span>
        </div>
        <p className="hero-hint">钱越松，股票、黄金、比特币越容易涨。</p>
      </section>

      <div className="responsive-card-grid">
        {indicators.map((item) => {
          const plain = indicatorPlain(item);
          const isOpen = expandedId === item.id;

          return (
            <article className="data-card" key={item.id}>
              <button
                type="button"
                className="signal-row"
                onClick={() => setExpandedId(isOpen ? null : item.id)}
                aria-expanded={isOpen}
              >
                <span className="signal-main">
                  <span className="signal-name">{plain.name}</span>
                  <span className="signal-effect">{plain.effect}</span>
                </span>
                <strong className="signal-word" style={{ color: plain.color }}>
                  {plain.word}
                </strong>
                <span className="chevron">{isOpen ? '▲' : '▼'}</span>
              </button>

              {isOpen && (
                <div className="detail-box">
                  <div className="detail-head">
                    <div>
                      <div className="detail-title">{item.name}</div>
                      <div className="macro-value">
                        {item.value}
                        {item.unit || ''}
                      </div>
                      <div className="card-subtitle">
                        {item.subtitle} · 得分 {Number(item.score).toFixed(0)}
                      </div>
                    </div>
                    <div className="sparkline-box">
                      <Sparkline data={item.sparkline} color={plain.color} height={44} />
                    </div>
                  </div>
                  {item.plain_desc && <p>{item.plain_desc}</p>}
                  {item.how_to_read && <p>{item.how_to_read}</p>}
                </div>
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
}
