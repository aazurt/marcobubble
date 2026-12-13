import React, { useState } from 'react';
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
  const [expandedSymbol, setExpandedSymbol] = useState(null);

  if (!Array.isArray(assets) || assets.length === 0) {
    return <div className="empty-state">暂无资产泡沫数据</div>;
  }

  return (
    <div className="tab-content">
      <div className="section-note">
        按泡沫分从高到低排序 · ≥75 过热（注意风险） · ≤25 低估（关注机会）
      </div>

      <div className="responsive-card-grid">
        {assets.map((asset) => {
          const score = Number(asset.bubble_score ?? 0);
          const color = getBubbleColor(score);
          const devPositive = Number(asset.ma200_dev) >= 0;
          const isOpen = expandedSymbol === asset.symbol;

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

              {asset.plain_verdict && (
                <div className="asset-verdict-pill">{asset.plain_verdict}</div>
              )}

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
                    {asset.weekly_rsi != null
                      ? Number(asset.weekly_rsi).toFixed(1)
                      : '--'}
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

              <div className="explain-wrap">
                <button
                  type="button"
                  className="explain-toggle"
                  onClick={() =>
                    setExpandedSymbol(isOpen ? null : asset.symbol)
                  }
                >
                  {isOpen ? '收起指标说明 ▲' : '？看不懂乖离/RSI/ERP，点此解读 ▼'}
                </button>
                {isOpen && (
                  <div className="explain-box">
                    {asset.what_is && (
                      <div>
                        <strong>标の紹介：</strong>
                        {asset.what_is}
                      </div>
                    )}
                    <div style={{ marginTop: 4 }}>
                      <strong>200日乖离：</strong>现价偏离 200 天均线的幅度，正得越多越贵，负得越多越跌深。
                    </div>
                    <div style={{ marginTop: 3 }}>
                      <strong>周RSI：</strong>衡量最近 14 周的买盘热度，高于 70 偏热，低于 30 偏冷。
                    </div>
                    <div style={{ marginTop: 3 }}>
                      <strong>PE / ERP：</strong>PE 是市盈率（回本年数）；ERP 是股票收益率减去 10Y 美债利率，越高说明买股票越划算，为负说明估值较贵。
                    </div>
                  </div>
                )}
              </div>
            </article>
          );
        })}
      </div>
    </div>
  );
}
