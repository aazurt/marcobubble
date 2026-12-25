import React, { useState } from 'react';
import WorldMap from './WorldMap';
import TempBar from './TempBar';
import { assetTemp, buildVerdict, evaluateCrossSignals } from '../utils/plain';

export default function HomeTab({ data, onNavigate }) {
  const [openSignalId, setOpenSignalId] = useState(null);
  const verdict = buildVerdict(data);
  const crossSignals = evaluateCrossSignals(data);
  const assets = data.world_bubble || [];
  const regions = data.regions || [];

  return (
    <div className="tab-content">
      <section className="verdict-card">
        <div className="verdict-eyebrow">今日结论</div>
        <div className="verdict-headline">
          {verdict.headline.split('，').map((clause, idx, all) => (
            <span key={clause}>
              {clause}
              {idx < all.length - 1 && '，'}
            </span>
          ))}
        </div>
        <div className="verdict-tiles">
          <button
            type="button"
            className="verdict-tile"
            onClick={() => onNavigate('macro')}
          >
            <span className="verdict-tile-label">市场上的钱</span>
            <strong style={{ color: verdict.money.color }}>{verdict.money.word}</strong>
          </button>
          <button
            type="button"
            className="verdict-tile"
            onClick={() => onNavigate('bubble')}
          >
            <span className="verdict-tile-label">资产价格</span>
            <strong style={{ color: verdict.price.color }}>{verdict.price.word}</strong>
          </button>
        </div>
      </section>

      {crossSignals.length > 0 && (
        <section className="data-card resonance-card">
          <h3 className="card-title">跨资产共振警报</h3>
          <div className="resonance-list">
            {crossSignals.map((sig) => {
              const isOpen = openSignalId === sig.id;
              return (
                <div
                  key={sig.id}
                  className={`resonance-item tone-${sig.tone || 'warm'}`}
                >
                  <button
                    type="button"
                    className="resonance-head"
                    onClick={() => setOpenSignalId(isOpen ? null : sig.id)}
                    aria-expanded={isOpen}
                  >
                    <span className="resonance-head-main">
                      <span
                        className="resonance-tag"
                        style={{ color: sig.color, borderColor: `${sig.color}55`, background: `${sig.color}18` }}
                      >
                        {sig.tag}
                      </span>
                      <strong className="resonance-title">{sig.title}</strong>
                    </span>
                    <span className="chevron">{isOpen ? '▲' : '▼'}</span>
                  </button>
                  <p className="resonance-summary">{sig.summary}</p>
                  {isOpen && Array.isArray(sig.evidence) && sig.evidence.length > 0 && (
                    <div className="resonance-evidence">
                      {sig.evidence.map((line, i) => (
                        <span key={i} className="resonance-pill">
                          {line}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}

      <div className="fold-split-grid">
        <section className="data-card">
          <h3 className="card-title">现在贵不贵</h3>
          <div className="temp-list">
            {assets.map((a) => {
              const temp = assetTemp(a.bubble_score);
              return (
                <div className="temp-row" key={a.symbol}>
                  <span className="temp-name">{a.name}</span>
                  <TempBar score={a.bubble_score} color={temp.color} />
                  <strong className="temp-word" style={{ color: temp.color }}>
                    {temp.word}
                  </strong>
                </div>
              );
            })}
          </div>
          <div className="temp-scale">
            <span>便宜</span>
            <span>正常</span>
            <span>太贵</span>
          </div>
        </section>

        {regions.length > 0 && (
          <section className="data-card">
            <h3 className="card-title">全球地图</h3>
            <WorldMap regions={regions} />
          </section>
        )}
      </div>
    </div>
  );
}
