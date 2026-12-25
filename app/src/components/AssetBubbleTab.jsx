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

function formatSignedPct(val, decimals = 2) {
  if (val == null) return '--';
  const num = Number(val);
  const sign = num > 0 ? '+' : '';
  return `${sign}${num.toFixed(decimals)}%`;
}

function describeDeviation(dev) {
  if (dev == null) return '';
  const num = Number(dev);
  return `比近200天均价${num >= 0 ? '高' : '低'} ${Math.abs(num).toFixed(1)}%`;
}

function BacktestPanel({ backtest }) {
  if (!backtest) {
    return (
      <div className="backtest-box">
        <div className="backtest-title">近 5 年信号回测</div>
        <div className="backtest-empty">
          下次行情数据更新后将自动展示过去 5 年亮「太贵 / 便宜」后的真实涨跌表现。
        </div>
      </div>
    );
  }

  const cheap = backtest.cheap;
  const hot = backtest.hot;

  return (
    <div className="backtest-box">
      <div className="backtest-title">近 {backtest.window_years || 5} 年历史信号回测</div>
      <div className="backtest-grid">
        <div className="backtest-card backtest-cheap">
          <div className="backtest-card-head">
            <span>亮「便宜」灯 (≤25分)</span>
            <strong>{cheap?.count || 0} 次</strong>
          </div>
          {cheap && cheap.count > 0 ? (
            <>
              <div className="backtest-stat">
                之后 3 个月平均{' '}
                <strong style={{ color: cheap.avg_3m >= 0 ? '#10b981' : '#ef4444' }}>
                  {formatSignedPct(cheap.avg_3m, 1)}
                </strong>
                （上涨概率 {cheap.up_rate_3m}%）
              </div>
              {cheap.last_date && (
                <div className="backtest-last">
                  最近一次 {cheap.last_date}：3 个月后 {formatSignedPct(cheap.last_3m, 1)}
                </div>
              )}
            </>
          ) : (
            <div className="backtest-last">近 5 年未触及深度便宜区</div>
          )}
        </div>

        <div className="backtest-card backtest-hot">
          <div className="backtest-card-head">
            <span>亮「太贵」灯 (≥75分)</span>
            <strong>{hot?.count || 0} 次</strong>
          </div>
          {hot && hot.count > 0 ? (
            <>
              <div className="backtest-stat">
                之后 3 个月平均{' '}
                <strong style={{ color: hot.avg_3m <= 0 ? '#ef4444' : '#f59e0b' }}>
                  {formatSignedPct(hot.avg_3m, 1)}
                </strong>
                （回调概率 {hot.down_rate_3m}%）
              </div>
              {hot.last_date && (
                <div className="backtest-last">
                  最近一次 {hot.last_date}：3 个月后 {formatSignedPct(hot.last_3m, 1)}
                </div>
              )}
            </>
          ) : (
            <div className="backtest-last">近 5 年未触及极端过热区</div>
          )}
        </div>
      </div>
      <div className="backtest-last" style={{ marginTop: 6, opacity: 0.8 }}>
        提示：5 年历史样本仅作直观参考，不用于参数寻优，不构成投资建议。
      </div>
    </div>
  );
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

                  <BacktestPanel backtest={asset.backtest} />
                </div>
              )}
            </article>
          );
        })}
      </div>
    </div>
  );
}
