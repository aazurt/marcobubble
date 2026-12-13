import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ACCESS_KEY_STORAGE_KEY,
  APP_VERSION,
  DATA_URL,
  NEWS_URL,
  VERSION_URL
} from './config';
import WorldMapTab from './components/WorldMapTab';
import MacroPulseTab from './components/MacroPulseTab';
import AssetBubbleTab from './components/AssetBubbleTab';
import NewsTab from './components/NewsTab';
import LockScreen from './components/LockScreen';
import SettingsModal from './components/SettingsModal';
import { unwrapEnvelope } from './utils/crypto';
import { checkForAppUpdate } from './utils/updater';
import {
  ensureNotificationChannel,
  evaluateAlerts,
  maybeSendLocalNotification
} from './utils/notifications';

export default function App() {
  const [activeTab, setActiveTab] = useState('map');
  const [data, setData] = useState(null);
  const [newsData, setNewsData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [isEncrypted, setIsEncrypted] = useState(false);
  const [locked, setLocked] = useState(false);
  const [lockError, setLockError] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);

  const [updateInfo, setUpdateInfo] = useState(null);
  const [checkingUpdate, setCheckingUpdate] = useState(false);

  const runUpdateCheck = useCallback(async () => {
    setCheckingUpdate(true);
    try {
      const info = await checkForAppUpdate(APP_VERSION, VERSION_URL);
      setUpdateInfo(info);
    } catch {
      // Silently ignore offline version check errors
    } finally {
      setCheckingUpdate(false);
    }
  }, []);

  const fetchAllData = useCallback(async (overrideKey) => {
    setLoading(true);
    setError(null);
    setLockError('');

    const keyToUse =
      overrideKey !== undefined
        ? overrideKey
        : localStorage.getItem(ACCESS_KEY_STORAGE_KEY) || '';

    try {
      const bust = `t=${Date.now()}`;
      const dataUrl = `${DATA_URL}${DATA_URL.includes('?') ? '&' : '?'}${bust}`;
      const newsUrl = `${NEWS_URL}${NEWS_URL.includes('?') ? '&' : '?'}${bust}`;

      const [dataRes, newsRes] = await Promise.all([
        fetch(dataUrl, { cache: 'no-store' }),
        fetch(newsUrl, { cache: 'no-store' }).catch(() => null)
      ]);

      if (!dataRes.ok) {
        throw new Error(`数据请求失败 (HTTP ${dataRes.status})`);
      }

      const rawDataEnv = await dataRes.json();
      const unwrappedData = await unwrapEnvelope(rawDataEnv, keyToUse);

      setIsEncrypted(unwrappedData.encrypted);
      setLocked(false);
      setData(unwrappedData.data);

      if (overrideKey !== undefined && unwrappedData.encrypted) {
        localStorage.setItem(ACCESS_KEY_STORAGE_KEY, overrideKey);
      }

      if (newsRes && newsRes.ok) {
        try {
          const rawNewsEnv = await newsRes.json();
          const unwrappedNews = await unwrapEnvelope(rawNewsEnv, keyToUse);
          setNewsData(unwrappedNews.data);
        } catch {
          // News is optional; keep dashboard working even if news decrypt fails
        }
      }

      const triggered = evaluateAlerts(unwrappedData.data);
      if (triggered.length > 0) {
        maybeSendLocalNotification(unwrappedData.data, triggered);
      }
    } catch (err) {
      if (err.code === 'NEED_ACCESS_KEY' || err.code === 'INVALID_ACCESS_KEY') {
        setIsEncrypted(true);
        setLocked(true);
        if (err.code === 'INVALID_ACCESS_KEY') {
          setLockError('访问密钥不正确，请核对后重试。');
        }
      } else {
        setError(`数据加载失败：${err.message}`);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    ensureNotificationChannel();
    fetchAllData();
    runUpdateCheck();
  }, [fetchAllData, runUpdateCheck]);

  const handleSaveKey = (newKey) => {
    localStorage.setItem(ACCESS_KEY_STORAGE_KEY, newKey);
    fetchAllData(newKey);
  };

  const handleClearKey = () => {
    localStorage.removeItem(ACCESS_KEY_STORAGE_KEY);
    setData(null);
    setNewsData(null);
    fetchAllData('');
  };

  const alerts = useMemo(() => evaluateAlerts(data), [data]);
  const hasSavedKey = Boolean(localStorage.getItem(ACCESS_KEY_STORAGE_KEY));

  if (locked) {
    return (
      <LockScreen
        errorMsg={lockError}
        loading={loading}
        onUnlock={(k) => fetchAllData(k)}
      />
    );
  }

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="top-bar-left">
          <div className="brand-row">
            <span className="brand-dot" />
            <h1 className="brand-title">MacroBubble</h1>
            <span className="ver-pill">v{APP_VERSION}</span>
            {isEncrypted && <span className="enc-pill">🔐 已加密</span>}
          </div>
          <div className="updated-time">
            更新：{data?.updated_at || (loading ? '加载中...' : '--')}
          </div>
        </div>

        <div className="top-bar-actions">
          <button
            type="button"
            className="icon-btn"
            onClick={() => setSettingsOpen(true)}
            aria-label="设置与更新"
          >
            ⚙{updateInfo?.hasUpdate && <span className="update-dot" />}
          </button>
          <button
            type="button"
            className="refresh-btn"
            onClick={() => fetchAllData()}
            disabled={loading}
            aria-label="手动刷新"
          >
            <span className={`refresh-icon ${loading ? 'spinning' : ''}`}>↻</span>
            <span>{loading ? '刷新中' : '刷新'}</span>
          </button>
        </div>
      </header>

      {updateInfo?.hasUpdate && (
        <div className="update-banner">
          <span>发现新版本 v{updateInfo.latestVersion}</span>
          <a
            href={updateInfo.apkUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="update-banner-btn"
          >
            下载更新
          </a>
        </div>
      )}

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
            <button
              type="button"
              className="retry-btn"
              onClick={() => fetchAllData()}
            >
              重试
            </button>
          </div>
        )}

        {!error && !data && loading && (
          <div className="loading-state">正在拉取最新监控数据...</div>
        )}

        {data && activeTab === 'map' && (
          <WorldMapTab
            summary={data.summary}
            regions={data.regions || []}
            worldBubble={data.world_bubble || []}
          />
        )}

        {data && activeTab === 'macro' && (
          <MacroPulseTab
            macroPulse={data.macro_pulse}
            summary={data.summary}
          />
        )}

        {data && activeTab === 'bubble' && (
          <AssetBubbleTab assets={data.world_bubble} />
        )}

        {activeTab === 'news' && <NewsTab newsData={newsData} />}
      </main>

      <nav className="bottom-nav" aria-label="主导航">
        <button
          type="button"
          className={`nav-item ${activeTab === 'map' ? 'active' : ''}`}
          onClick={() => setActiveTab('map')}
        >
          <span className="nav-icon">🌐</span>
          <span className="nav-label">全球地图</span>
        </button>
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
        <button
          type="button"
          className={`nav-item ${activeTab === 'news' ? 'active' : ''}`}
          onClick={() => setActiveTab('news')}
        >
          <span className="nav-icon">⚡</span>
          <span className="nav-label">突发快讯</span>
        </button>
      </nav>

      <SettingsModal
        isOpen={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        isEncrypted={isEncrypted}
        hasSavedKey={hasSavedKey}
        onSaveKey={handleSaveKey}
        onClearKey={handleClearKey}
        updateInfo={updateInfo}
        checkingUpdate={checkingUpdate}
        onCheckUpdate={runUpdateCheck}
      />
    </div>
  );
}
