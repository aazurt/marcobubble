import React, { useEffect, useState } from 'react';
import {
  PORTFOLIO_BUCKETS,
  loadCustomAlerts,
  loadPortfolio,
  loadPortfolioPlan,
  saveCustomAlerts,
  savePortfolio,
  savePortfolioPlan
} from '../utils/portfolio';

export default function PortfolioModal({ isOpen, onClose, assets = [], onChanged }) {
  const [alloc, setAlloc] = useState({});
  const [targetAlloc, setTargetAlloc] = useState({});
  const [monthlyContribution, setMonthlyContribution] = useState('');
  const [bulletPoolPct, setBulletPoolPct] = useState('');
  const [lastRebalanceDate, setLastRebalanceDate] = useState('');
  const [alerts, setAlerts] = useState([]);
  const [newSymbol, setNewSymbol] = useState('SPY');
  const [newType, setNewType] = useState('cheap');
  const [newPrice, setNewPrice] = useState('');

  useEffect(() => {
    if (isOpen) {
      setAlloc(loadPortfolio());
      const plan = loadPortfolioPlan();
      setTargetAlloc(plan.targetAlloc || {});
      setMonthlyContribution(plan.monthlyContribution ? String(plan.monthlyContribution) : '');
      setBulletPoolPct(plan.bulletPoolPct ? String(plan.bulletPoolPct) : '');
      setLastRebalanceDate(plan.lastRebalanceDate || '');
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

  const handleTargetChange = (id, val) => {
    const cleaned = val === '' ? '' : Math.max(0, Math.min(100, Number(val) || 0));
    setTargetAlloc((prev) => ({ ...prev, [id]: cleaned }));
  };

  const handleSaveAll = () => {
    savePortfolio(alloc);
    savePortfolioPlan({
      targetAlloc,
      monthlyContribution: Math.max(0, Number(monthlyContribution) || 0),
      bulletPoolPct: Math.max(0, Math.min(100, Number(bulletPoolPct) || 0)),
      lastRebalanceDate: lastRebalanceDate || ''
    });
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
                <div className="portfolio-dual-inputs">
                  <div className="portfolio-num-wrap">
                    <span className="mini-tag">现</span>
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
                  <div className="portfolio-num-wrap">
                    <span className="mini-tag">目标</span>
                    <input
                      type="number"
                      min="0"
                      max="100"
                      inputMode="numeric"
                      className="portfolio-num-input"
                      placeholder="-"
                      value={targetAlloc[b.id] ?? ''}
                      onChange={(e) => handleTargetChange(b.id, e.target.value)}
                    />
                    <span>%</span>
                  </div>
                </div>
              </div>
            ))}
          </div>
          <div className="portfolio-plan-extras">
            <div className="portfolio-input-row">
              <span>每月新增定投（现金流优先补仓）</span>
              <input
                type="number"
                min="0"
                inputMode="numeric"
                className="portfolio-num-input wide"
                placeholder="如 5000"
                value={monthlyContribution}
                onChange={(e) => setMonthlyContribution(e.target.value)}
              />
            </div>
            <div className="portfolio-input-row">
              <span>当前备用子弹池占比（上限 20%）</span>
              <div className="portfolio-num-wrap">
                <input
                  type="number"
                  min="0"
                  max="100"
                  inputMode="numeric"
                  className="portfolio-num-input"
                  placeholder="0"
                  value={bulletPoolPct}
                  onChange={(e) => setBulletPoolPct(e.target.value)}
                />
                <span>%</span>
              </div>
            </div>
            <div className="portfolio-input-row">
              <span>上次再平衡日期（90天冷静期）</span>
              <input
                type="date"
                className="portfolio-date-input"
                value={lastRebalanceDate}
                onChange={(e) => setLastRebalanceDate(e.target.value)}
              />
            </div>
          </div>
          <button type="button" className="primary-action-btn" onClick={handleSaveAll}>
            保存仓位与 5/25 计划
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
