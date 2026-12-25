import React, { useEffect, useState } from 'react';
import {
  PORTFOLIO_BUCKETS,
  loadCustomAlerts,
  loadPortfolio,
  saveCustomAlerts,
  savePortfolio
} from '../utils/portfolio';

export default function PortfolioModal({ isOpen, onClose, assets = [], onChanged }) {
  const [alloc, setAlloc] = useState({});
  const [alerts, setAlerts] = useState([]);
  const [newSymbol, setNewSymbol] = useState('SPY');
  const [newType, setNewType] = useState('cheap');
  const [newPrice, setNewPrice] = useState('');

  useEffect(() => {
    if (isOpen) {
      setAlloc(loadPortfolio());
      setAlerts(loadCustomAlerts());
      if (assets.length > 0) {
        setNewSymbol(assets[0].symbol);
      }
    }
  }, [isOpen, assets]);

  if (!isOpen) return null;

  const totalPct = PORTFOLIO_BUCKETS.reduce(
    (sum, b) => sum + Math.max(0, Number(alloc[b.id] || 0)),
    0
  );

  const handleAllocChange = (id, val) => {
    const cleaned = val === '' ? '' : Math.max(0, Math.min(100, Number(val) || 0));
    setAlloc((prev) => ({ ...prev, [id]: cleaned }));
  };

  const handleSaveAll = () => {
    savePortfolio(alloc);
    saveCustomAlerts(alerts);
    if (onChanged) onChanged();
    onClose();
  };

  const handleAddAlert = () => {
    const needsPrice = newType === 'price_above' || newType === 'price_below';
    const priceNum = Number(newPrice);
    if (needsPrice && (!Number.isFinite(priceNum) || priceNum <= 0)) return;
    const next = [
      ...alerts,
      {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
        symbol: newSymbol,
        type: newType,
        targetPrice: needsPrice ? priceNum : null
      }
    ];
    setAlerts(next);
    saveCustomAlerts(next);
    setNewPrice('');
    if (onChanged) onChanged();
  };

  const handleDeleteAlert = (id) => {
    const next = alerts.filter((a) => a.id !== id);
    setAlerts(next);
    saveCustomAlerts(next);
    if (onChanged) onChanged();
  };

  const assetNameBySymbol = Object.fromEntries(assets.map((a) => [a.symbol, a.name]));
  const typeLabel = (r) => {
    if (r.type === 'cheap') return '跌入便宜区 (≤25分)';
    if (r.type === 'hot') return '涨入太贵区 (≥75分)';
    if (r.type === 'price_above') return `价格 ≥ ${r.targetPrice}`;
    return `价格 ≤ ${r.targetPrice}`;
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h3 className="modal-title">我的仓位与自定义提醒</h3>
          <button type="button" className="modal-close" onClick={onClose}>
            ✕
          </button>
        </div>

        <section className="modal-section">
          <div className="modal-section-title">
            大类仓位比例（仅存本机 · 合计 {totalPct}%）
          </div>
          <div className="portfolio-inputs">
            {PORTFOLIO_BUCKETS.map((b) => (
              <div key={b.id} className="portfolio-input-row">
                <span>{b.label}</span>
                <div className="portfolio-num-wrap">
                  <input
                    type="number"
                    min="0"
                    max="100"
                    inputMode="numeric"
                    className="portfolio-num-input"
                    placeholder="0"
                    value={alloc[b.id] ?? ''}
                    onChange={(e) => handleAllocChange(b.id, e.target.value)}
                  />
                  <span>%</span>
                </div>
              </div>
            ))}
          </div>
          <button type="button" className="primary-action-btn" onClick={handleSaveAll}>
            保存仓位并体检
          </button>
        </section>

        <section className="modal-section">
          <div className="modal-section-title">自定义资产提醒</div>
          <div className="custom-alert-form">
            <select
              className="alert-select"
              value={newSymbol}
              onChange={(e) => setNewSymbol(e.target.value)}
            >
              {assets.map((a) => (
                <option key={a.symbol} value={a.symbol}>
                  {a.name}（现价 {a.price}）
                </option>
              ))}
            </select>
            <select
              className="alert-select"
              value={newType}
              onChange={(e) => setNewType(e.target.value)}
            >
              <option value="cheap">跌入便宜区 (≤25分)</option>
              <option value="hot">涨入太贵区 (≥75分)</option>
              <option value="price_above">价格涨破目标价</option>
              <option value="price_below">价格跌破目标价</option>
            </select>
            {(newType === 'price_above' || newType === 'price_below') && (
              <input
                type="number"
                step="any"
                className="lock-input"
                placeholder="输入目标价格（如 90）"
                value={newPrice}
                onChange={(e) => setNewPrice(e.target.value)}
              />
            )}
            <button type="button" className="secondary-action-btn" onClick={handleAddAlert}>
              + 添加这条提醒
            </button>
          </div>

          {alerts.length > 0 && (
            <div className="custom-alert-list">
              {alerts.map((r) => (
                <div key={r.id} className="custom-alert-row">
                  <span>
                    <strong>{assetNameBySymbol[r.symbol] || r.symbol}</strong> · {typeLabel(r)}
                  </span>
                  <button
                    type="button"
                    className="alert-del-btn"
                    onClick={() => handleDeleteAlert(r.id)}
                  >
                    删除
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
