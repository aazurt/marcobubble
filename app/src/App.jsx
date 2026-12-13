import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { DATA_URL } from './config';
import MacroPulseTab from './components/MacroPulseTab';
import AssetBubbleTab from './components/AssetBubbleTab';
import {
  evaluateAlerts,
  maybeSendLocalNotification
} from './utils/notifications';

export default function App() {
  const [activeTab, setActiveTab] = useState('macro');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const fetchDashboardData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const separator = DATA_URL.includes('?') ? '&' : '?';
      const url = `${DATA_URL}${separator}t=${Date.now()}`;
      const res = await fetch(url, { cache: 'no-store' });
      if (!res.ok) {
        throw new Error(`HTTP ${res.status}`);
      }
      const json = await res.json();
      setData(json);

      const triggered = evaluateAlerts(json);
      if (triggered.length > 0) {
        maybeSendLocalNotification(json, triggered);
      }
    } catch (err) {
      setError(`数据加载失败：${err.message}`);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchDashboardData();
  }, [fetchDashboardData]);

  const alerts = useMemo(() => evaluateAlerts(data), [data]);

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="top-bar-left">
          <div className="brand-row">
            <span className="brand-dot" />
            <h1 className="brand-title">MacroBubble</h1>
            <span className="ver-pill">v2.0</span>
          </div>
          <div className="updated-time">
            更新：{data?.updated_at || (loading ? '加载中...' : '--')}
          </div>
        </div>

        <button
          type="button"
          className="refresh-btn"
          onClick={fetchDashboardData}
          disabled={loading}
          aria-label="手动刷新"
        >
          <span className={`refresh-icon ${loading ? 'spinning' : ''}`}>↻</span>
          <span>{loading ? '刷新中' : '刷新'}</span>
        </button>
      </header>

      {alerts.length > 0 && (
        <div className="alert-banner" role="alert">
          <div className="alert-banner-header">
            <span className="alert-dot" />
            <strong>异动警报 ({alerts.length})</strong>
          </div>
          <div className="alert-chips">
            {alerts.map((a, idx) => (
              <span
                key={`${a.label}-${idx}`}
                className={`alert-chip ${
                  a.level === 'opportunity' ? 'alert-chip-green' : 'alert-chip-red'
                }`}
              >
                {a.label} · {a.detail}
              </span>
            ))}
          </div>
        </div>
      )}

      <main className="main-scroll">
        {error && (
          <div className="error-card">
            <div>{error}</div>
            <button type="button" className="retry-btn" onClick={fetchDashboardData}>
              重试
            </button>
          </div>
        )}

        {!error && !data && loading && (
          <div className="loading-state">正在拉取最新监控数据...</div>
        )}

        {data && activeTab === 'macro' && (
          <MacroPulseTab macroPulse={data.macro_pulse} />
        )}

        {data && activeTab === 'bubble' && (
          <AssetBubbleTab assets={data.world_bubble} />
        )}
      </main>

      <nav className="bottom-nav" aria-label="主导航">
        <button
          type="button"
          className={`nav-item ${activeTab === 'macro' ? 'active' : ''}`}
          onClick={() => setActiveTab('macro')}
        >
          <span className="nav-icon">◉</span>
          <span className="nav-label">宏观脉搏</span>
        </button>
        <button
          type="button"
          className={`nav-item ${activeTab === 'bubble' ? 'active' : ''}`}
          onClick={() => setActiveTab('bubble')}
        >
          <span className="nav-icon">◈</span>
          <span className="nav-label">资产泡沫</span>
        </button>
      </nav>
    </div>
  );
}
