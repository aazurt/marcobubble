import React from 'react';
import WorldMap from './WorldMap';
import TempBar from './TempBar';
import { assetTemp, buildVerdict } from '../utils/plain';

export default function HomeTab({ data, onNavigate }) {
  const verdict = buildVerdict(data);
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
