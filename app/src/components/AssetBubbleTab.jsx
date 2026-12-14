import React, { useState } from 'react';
import Sparkline from './Sparkline';
import TempBar from './TempBar';
import { assetTemp } from '../utils/plain';

function formatPrice(price) {
  if (price == null) return '--';
  const num = Number(price);
  if (num >= 1000) {
    return num.toLocaleString('en-US', {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2
    });
  }
  return num.toFixed(2);
}

function formatSignedPct(val) {
  if (val == null) return '--';
  const num = Number(val);
  const sign = num > 0 ? '+' : '';
  return `${sign}${num.toFixed(2)}%`;
}

function describeDeviation(dev) {
  if (dev == null) return '';
  const num = Number(dev);
  return `比近200天均价${num >= 0 ? '高' : '低'} ${Math.abs(num).toFixed(1)}%`;
}

export default function AssetBubbleTab({ assets }) {
  const [expandedSymbol, setExpandedSymbol] = useState(null);

  if (!Array.isArray(assets) || assets.length === 0) {
    return <div className="empty-state">暂无数据</div>;
  }

  return (
    <div className="tab-content">
      <div className="responsive-card-grid">
        {assets.map((asset) => {
          const score = Number(asset.bubble_score ?? 0);
          const temp = assetTemp(score);
          const isOpen = expandedSymbol === asset.symbol;

          return (
            <article className="data-card" key={asset.symbol}>
              <button
                type="button"
                className="signal-row"
                onClick={() => setExpandedSymbol(isOpen ? null : asset.symbol)}
                aria-expanded={isOpen}
              >
                <span className="signal-main">
                  <span className="signal-name">{asset.name}</span>
                  <span className="signal-effect">
                    {describeDeviation(asset.ma200_dev)}
                  </span>
                </span>
                <strong className="signal-word" style={{ color: temp.color }}>
                  {temp.word}
                </strong>
                <span className="chevron">{isOpen ? '▲' : '▼'}</span>
              </button>

              <TempBar score={score} color={temp.color} />

              {isOpen && (
                <div className="detail-box">
                  <div className="detail-head">
                    <div>
                      <div className="detail-title">
                        {asset.symbol} · 现价 {formatPrice(asset.price)}
                      </div>
                      <div className="card-subtitle">
                        贵不贵得分 {score.toFixed(0)}（75 以上太贵，25 以下便宜）
                      </div>
                    </div>
                    <div className="sparkline-box">
                      <Sparkline data={asset.sparkline} color={temp.color} height={44} />
                    </div>
                  </div>

                  {asset.what_is && <p>{asset.what_is}</p>}

                  <div className="metrics-grid">
                    <div className="metric-cell">
                      <span className="metric-label">比200天均价</span>
                      <span className="metric-val">{formatSignedPct(asset.ma200_dev)}</span>
                    </div>
                    <div className="metric-cell">
                      <span className="metric-label">买盘热度 RSI</span>
                      <span className="metric-val">
                        {asset.weekly_rsi != null
                          ? Number(asset.weekly_rsi).toFixed(0)
                          : '--'}
                      </span>
                    </div>
                    {asset.pe != null && (
                      <div className="metric-cell">
                        <span className="metric-label">市盈率 PE</span>
                        <span className="metric-val">{Number(asset.pe).toFixed(1)}</span>
                      </div>
                    )}
                    {asset.erp != null && (
                      <div className="metric-cell">
                        <span className="metric-label">比存美债多赚 ERP</span>
                        <span className="metric-val">{formatSignedPct(asset.erp)}</span>
                      </div>
                    )}
                  </div>
                  <p>
                    价格比均价高得越多、买盘越热（RSI 高于 70）、市盈率越高，就越贵。
                  </p>
                </div>
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
}
