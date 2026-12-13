import React from 'react';
import Sparkline from './Sparkline';

function getBubbleColor(score) {
  if (score >= 75) return '#ef4444';
  if (score <= 25) return '#10b981';
  return '#38bdf8';
}

function getBubbleBadgeClass(status) {
  if (status === '过热') return 'badge badge-red';
  if (status === '低估') return 'badge badge-green';
  return 'badge badge-blue';
}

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

export default function AssetBubbleTab({ assets }) {
  if (!Array.isArray(assets) || assets.length === 0) {
    return <div className="empty-state">暂无资产泡沫数据</div>;
  }

  return (
    <div className="tab-content">
      <div className="section-note">
        按泡沫分从高到低排序 · ≥75 过热 · ≤25 低估（剔除5年绝对价格分位）
      </div>

      <div className="card-list">
        {assets.map((asset) => {
          const score = Number(asset.bubble_score ?? 0);
          const color = getBubbleColor(score);
          const devPositive = Number(asset.ma200_dev) >= 0;

          return (
            <article className="data-card" key={asset.symbol}>
              <div className="asset-top-row">
                <div className="asset-identity">
                  <div className="asset-name-row">
                    <h3 className="asset-name">{asset.name}</h3>
                    <span className="symbol-tag">{asset.symbol}</span>
                    {asset.category && (
                      <span className="cat-tag">{asset.category}</span>
                    )}
                  </div>
                  <div className="asset-price">
                    现价 <strong>{formatPrice(asset.price)}</strong>
                  </div>
                </div>

                <div className="asset-score-col">
                  <div className="asset-score-num" style={{ color }}>
                    {score.toFixed(1)}
                  </div>
                  <span className={getBubbleBadgeClass(asset.status)}>
                    {asset.status}
                  </span>
                </div>
              </div>

              <div className="asset-sparkline-wrap">
                <Sparkline data={asset.sparkline} color={color} height={46} />
              </div>

              <div className="metrics-grid">
                <div className="metric-cell">
                  <span className="metric-label">200日乖离</span>
                  <span
                    className="metric-val"
                    style={{ color: devPositive ? '#f87171' : '#34d399' }}
                  >
                    {formatSignedPct(asset.ma200_dev)}
                  </span>
                </div>
                <div className="metric-cell">
                  <span className="metric-label">周RSI(14)</span>
                  <span className="metric-val">
                    {asset.weekly_rsi != null ? Number(asset.weekly_rsi).toFixed(1) : '--'}
                  </span>
                </div>
                <div className="metric-cell">
                  <span className="metric-label">PE (TTM)</span>
                  <span className="metric-val">
                    {asset.pe != null ? Number(asset.pe).toFixed(1) : 'N/A'}
                  </span>
                </div>
                <div className="metric-cell">
                  <span className="metric-label">ERP</span>
                  <span className="metric-val">
                    {asset.erp != null ? formatSignedPct(asset.erp) : 'N/A'}
                  </span>
                </div>
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
