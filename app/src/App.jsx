import React, { useCallback, useEffect, useState } from 'react';
import { Capacitor } from '@capacitor/core';
import { LocalNotifications } from '@capacitor/local-notifications';
import {
  ACCESS_KEY_STORAGE_KEY,
  APP_VERSION,
  DATA_URL,
  NEWS_URL,
  VERSION_URL
} from './config';
import HomeTab from './components/HomeTab';
import MacroPulseTab from './components/MacroPulseTab';
import AssetBubbleTab from './components/AssetBubbleTab';
import NewsTab from './components/NewsTab';
import LockScreen from './components/LockScreen';
import SettingsModal from './components/SettingsModal';
import PortfolioModal from './components/PortfolioModal';
import { unwrapEnvelope } from './utils/crypto';
import { checkForAppUpdate } from './utils/updater';
import {
  ensureNotificationChannel,
  evaluateAlerts,
  getNotificationPrefs,
  maybeSendLocalNotification,
  maybeSendNewsNotifications
} from './utils/notifications';
import { syncBackgroundWorkerConfig } from './utils/backgroundSync';

export default function App() {
  const [activeTab, setActiveTab] = useState('home');
  const [data, setData] = useState(null);
  const [newsData, setNewsData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [isEncrypted, setIsEncrypted] = useState(false);
  const [locked, setLocked] = useState(false);
  const [lockError, setLockError] = useState('');
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [portfolioOpen, setPortfolioOpen] = useState(false);
  const [portfolioTick, setPortfolioTick] = useState(0);

  const [updateInfo, setUpdateInfo] = useState(null);
  const [checkingUpdate, setCheckingUpdate] = useState(false);

  const syncNativeBg = useCallback((overrideKey) => {
    const key =
      overrideKey !== undefined
        ? overrideKey
        : localStorage.getItem(ACCESS_KEY_STORAGE_KEY) || '';
    const prefs = getNotificationPrefs();
    syncBackgroundWorkerConfig({
      accessKey: key,
      bgEnabled: prefs.backgroundSync,
      digestEnabled: prefs.dailyDigest
    });
  }, []);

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

  const fetchAllData = useCallback(
    async (overrideKey) => {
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

        syncNativeBg(keyToUse);

        if (newsRes && newsRes.ok) {
          try {
            const rawNewsEnv = await newsRes.json();
            const unwrappedNews = await unwrapEnvelope(rawNewsEnv, keyToUse);
            setNewsData(unwrappedNews.data);
            maybeSendNewsNotifications(unwrappedNews.data);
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
            setLockError('密码不对，再试一次。');
          }
        } else {
          setError(`数据加载失败：${err.message}`);
        }
      } finally {
        setLoading(false);
      }
    },
    [syncNativeBg]
  );

  useEffect(() => {
    ensureNotificationChannel();
    fetchAllData();
    runUpdateCheck();
  }, [fetchAllData, runUpdateCheck]);

  useEffect(() => {
    if (!Capacitor.isNativePlatform()) return undefined;
    let handle = null;
    LocalNotifications.addListener('localNotificationActionPerformed', (event) => {
      const targetTab = event?.notification?.extra?.tab;
      if (targetTab && ['home', 'macro', 'bubble', 'news'].includes(targetTab)) {
        setActiveTab(targetTab);
      }
    }).then((listener) => {
      handle = listener;
    });
    return () => {
      if (handle && typeof handle.remove === 'function') {
        handle.remove();
      }
    };
  }, []);

  const handleSaveKey = (newKey) => {
    localStorage.setItem(ACCESS_KEY_STORAGE_KEY, newKey);
    syncNativeBg(newKey);
    fetchAllData(newKey);
  };

  const handleClearKey = () => {
    localStorage.removeItem(ACCESS_KEY_STORAGE_KEY);
    syncNativeBg('');
    setData(null);
    setNewsData(null);
    fetchAllData('');
  };

  const hasSavedKey = Boolean(localStorage.getItem(ACCESS_KEY_STORAGE_KEY));
  const latestNewsItem =
    Array.isArray(newsData?.items) && newsData.items.length > 0
      ? [...newsData.items].sort((a, b) => (Number(b.ts) || 0) - (Number(a.ts) || 0))[0]
      : null;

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
            <h1 className="brand-title">marcobubble</h1>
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

        {data && activeTab === 'home' && (
          <HomeTab
            data={data}
            newsData={newsData}
            onNavigate={setActiveTab}
            onOpenPortfolio={() => setPortfolioOpen(true)}
            portfolioTick={portfolioTick}
          />
        )}

        {data && activeTab === 'macro' && (
          <MacroPulseTab macroPulse={data.macro_pulse} />
        )}

        {data && activeTab === 'bubble' && (
          <AssetBubbleTab assets={data.world_bubble} />
        )}

        {activeTab === 'news' && (newsData || !loading) && (
          <NewsTab newsData={newsData} />
        )}
      </main>

      <nav className="bottom-nav" aria-label="主导航">
        <button
          type="button"
          className={`nav-item ${activeTab === 'home' ? 'active' : ''}`}
          onClick={() => setActiveTab('home')}
        >
          <span className="nav-icon">◎</span>
          <span className="nav-label">结论</span>
        </button>
        <button
          type="button"
          className={`nav-item ${activeTab === 'macro' ? 'active' : ''}`}
          onClick={() => setActiveTab('macro')}
        >
          <span className="nav-icon">◉</span>
          <span className="nav-label">钱松不松</span>
        </button>
        <button
          type="button"
          className={`nav-item ${activeTab === 'bubble' ? 'active' : ''}`}
          onClick={() => setActiveTab('bubble')}
        >
          <span className="nav-icon">◈</span>
          <span className="nav-label">贵不贵</span>
        </button>
        <button
          type="button"
          className={`nav-item ${activeTab === 'news' ? 'active' : ''}`}
          onClick={() => setActiveTab('news')}
        >
          <span className="nav-icon">✦</span>
          <span className="nav-label">大事</span>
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
        dataUpdatedAt={data?.updated_at}
        newsUpdatedAt={newsData?.updated_at}
        latestNewsItem={latestNewsItem}
        onPrefsChanged={() => syncNativeBg()}
        onOpenPortfolio={() => {
          setSettingsOpen(false);
          setPortfolioOpen(true);
        }}
      />

      <PortfolioModal
        isOpen={portfolioOpen}
        onClose={() => setPortfolioOpen(false)}
        assets={data?.world_bubble || []}
        onChanged={() => setPortfolioTick((t) => t + 1)}
      />
    </div>
  );
}
