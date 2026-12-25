import { Capacitor } from '@capacitor/core';
import { LocalNotifications } from '@capacitor/local-notifications';
import { evaluateCrossSignals } from './plain';
import { evaluateCustomAlerts } from './portfolio';
import {
  NEWS_NOTIFIED_KEYS_STORAGE_KEY,
  NOTIFICATION_PREFS_STORAGE_KEY,
  NOTIFICATION_STORAGE_KEY
} from '../config';

const ALERT_CHANNEL_ID = 'macrobubble_alerts_high';
const NEWS_CHANNEL_ID = 'macrobubble_news_high';
const MAX_STORED_NEWS_KEYS = 80;

const DEFAULT_PREFS = {
  newsSummary: true,
  valuationAlerts: true,
  backgroundSync: true,
  dailyDigest: true
};

export function getNotificationPrefs() {
  try {
    const raw = localStorage.getItem(NOTIFICATION_PREFS_STORAGE_KEY);
    if (!raw) return { ...DEFAULT_PREFS };
    const parsed = JSON.parse(raw);
    return {
      newsSummary:
        typeof parsed.newsSummary === 'boolean'
          ? parsed.newsSummary
          : DEFAULT_PREFS.newsSummary,
      valuationAlerts:
        typeof parsed.valuationAlerts === 'boolean'
          ? parsed.valuationAlerts
          : DEFAULT_PREFS.valuationAlerts,
      backgroundSync:
        typeof parsed.backgroundSync === 'boolean'
          ? parsed.backgroundSync
          : DEFAULT_PREFS.backgroundSync,
      dailyDigest:
        typeof parsed.dailyDigest === 'boolean'
          ? parsed.dailyDigest
          : DEFAULT_PREFS.dailyDigest
    };
  } catch {
    return { ...DEFAULT_PREFS };
  }
}

export function saveNotificationPrefs(nextPrefs) {
  const merged = { ...getNotificationPrefs(), ...nextPrefs };
  try {
    localStorage.setItem(NOTIFICATION_PREFS_STORAGE_KEY, JSON.stringify(merged));
  } catch {
    // Ignore storage quota errors
  }
  return merged;
}

/**
 * Create high-importance Android notification channels so Xiaomi HyperOS / MIUI
 * displays heads-up floating banners instead of silently folding notifications.
 */
export async function ensureNotificationChannel() {
  if (!Capacitor.isNativePlatform()) return;
  try {
    await LocalNotifications.createChannel({
      id: NEWS_CHANNEL_ID,
      name: '大事摘要',
      description: '重要财经新闻与 AI 摘要提醒',
      importance: 5, // IMPORTANCE_HIGH -> heads-up banner on Android / HyperOS
      visibility: 1, // PUBLIC
      vibration: true,
      lights: true
    });
    await LocalNotifications.createChannel({
      id: ALERT_CHANNEL_ID,
      name: '估值与流动性提醒',
      description: '钱变紧，或者有资产太贵、变便宜时提醒你',
      importance: 5,
      visibility: 1,
      vibration: true,
      lights: true
    });
  } catch (err) {
    console.warn('createChannel warning:', err);
  }
}

async function ensurePermission() {
  await ensureNotificationChannel();
  let perm = await LocalNotifications.checkPermissions();
  if (perm.display !== 'granted') {
    perm = await LocalNotifications.requestPermissions();
  }
  return perm.display === 'granted';
}

function getItemKey(item) {
  return item?.key || item?.url || item?.title_zh || item?.title || '';
}

function getImpactPrefix(item) {
  const asset = Array.isArray(item?.affected_assets) ? item.affected_assets[0] : '';
  if (item?.impact === '偏利好') return asset ? `【利好${asset}】` : '【利好】';
  if (item?.impact === '偏利空') return asset ? `【利空${asset}】` : '【利空】';
  return item?.is_breaking ? '【突发】' : '【大事】';
}

function buildNewsNotificationPayload(item) {
  const prefix = getImpactPrefix(item);
  const titleText = item?.title_zh || item?.title || '最新财经大事';
  const title = `${prefix}${titleText}`;
  const takeaway = (item?.takeaway || item?.summary_zh || item?.what || '').trim();
  const body = takeaway || '点击查看详细解读与数据。';

  const parts = [];
  if (takeaway) parts.push(`结论：${takeaway}`);
  const facts = Array.isArray(item?.facts) ? item.facts.slice(0, 3) : [];
  if (facts.length > 0) {
    const factLine = facts
      .map((f) => `${f.label ? `${f.label} ` : ''}${f.value || ''}`.trim())
      .filter(Boolean)
      .join(' · ');
    if (factLine) parts.push(`数据：${factLine}`);
  }
  const what = (item?.what || '').trim();
  if (what && what !== takeaway) {
    parts.push(what);
  }
  const largeBody = parts.join('\n') || body;

  return { title, body, largeBody };
}

export function evaluateAlerts(data) {
  if (!data) return [];
  const alerts = [];

  const macroScore = data?.macro_pulse?.score;
  if (typeof macroScore === 'number' && macroScore <= 30) {
    alerts.push({
      type: 'macro',
      level: 'danger',
      label: '市场上的钱很紧'
    });
  }

  const assets = Array.isArray(data?.world_bubble) ? data.world_bubble : [];
  for (const asset of assets) {
    if (typeof asset.bubble_score !== 'number') continue;
    if (asset.bubble_score >= 75) {
      alerts.push({
        type: 'overheat',
        level: 'danger',
        label: `${asset.name}太贵了`
      });
    } else if (asset.bubble_score <= 25) {
      alerts.push({
        type: 'undervalued',
        level: 'opportunity',
        label: `${asset.name}便宜了`
      });
    }
  }

  const resonance = evaluateCrossSignals(data).filter(
    (s) => s.tone === 'hot' || s.tone === 'warm'
  );
  for (const sig of resonance) {
    alerts.push({
      type: 'resonance',
      level: sig.tone === 'hot' ? 'danger' : 'warning',
      label: `【${sig.tag}】${sig.title}`
    });
  }

  const customHits = evaluateCustomAlerts(data?.world_bubble);
  for (const hit of customHits) {
    alerts.push(hit);
  }

  return alerts;
}

export async function maybeSendLocalNotification(data, alerts) {
  if (!data?.updated_at || !alerts || alerts.length === 0) return;
  const prefs = getNotificationPrefs();
  if (!prefs.valuationAlerts) return;

  try {
    const lastNotified = localStorage.getItem(NOTIFICATION_STORAGE_KEY);
    if (lastNotified === data.updated_at) {
      return;
    }

    if (!Capacitor.isNativePlatform()) {
      return;
    }

    const granted = await ensurePermission();
    if (!granted) return;

    await LocalNotifications.schedule({
      notifications: [
        {
          id: Math.floor(Date.now() % 2147483647),
          channelId: ALERT_CHANNEL_ID,
          title: 'marcobubble 估值提醒',
          body: alerts.map((a) => a.label).join('；'),
          schedule: { at: new Date(Date.now() + 500) },
          extra: { updated_at: data.updated_at, tab: 'bubble' }
        }
      ]
    });

    localStorage.setItem(NOTIFICATION_STORAGE_KEY, data.updated_at);
  } catch (err) {
    console.warn('LocalNotification error:', err);
  }
}

export async function maybeSendNewsNotifications(newsData) {
  const items = Array.isArray(newsData?.items) ? newsData.items : [];
  if (items.length === 0) return;

  const prefs = getNotificationPrefs();
  if (!prefs.newsSummary) return;

  try {
    const sorted = [...items].sort((a, b) => (Number(b.ts) || 0) - (Number(a.ts) || 0));
    const rawSeen = localStorage.getItem(NEWS_NOTIFIED_KEYS_STORAGE_KEY);
    let seenKeys = [];
    if (rawSeen) {
      try {
        const parsed = JSON.parse(rawSeen);
        if (Array.isArray(parsed)) seenKeys = parsed;
      } catch {
        seenKeys = [];
      }
    }

    const isFirstRun = seenKeys.length === 0;
    const seenSet = new Set(seenKeys);
    const freshItems = sorted.filter((item) => {
      const k = getItemKey(item);
      return k && !seenSet.has(k);
    });

    if (freshItems.length === 0) return;

    const allKeys = sorted.map(getItemKey).filter(Boolean);
    const nextSeen = Array.from(new Set([...allKeys, ...seenKeys])).slice(0, MAX_STORED_NEWS_KEYS);

    if (!Capacitor.isNativePlatform()) {
      localStorage.setItem(NEWS_NOTIFIED_KEYS_STORAGE_KEY, JSON.stringify(nextSeen));
      return;
    }

    const granted = await ensurePermission();
    if (!granted) return;

    const notifications = [];
    const baseId = Math.floor(Date.now() % 2000000000);

    if (isFirstRun) {
      // First run after install: send 1 summary notification for the latest headline so we don't spam
      const top = freshItems[0];
      const payload = buildNewsNotificationPayload(top);
      notifications.push({
        id: baseId + 1,
        channelId: NEWS_CHANNEL_ID,
        title: payload.title,
        body: payload.body,
        largeBody: payload.largeBody,
        schedule: { at: new Date(Date.now() + 600) },
        extra: { tab: 'news', newsKey: getItemKey(top) }
      });
    } else if (freshItems.length <= 2) {
      // 1-2 new stories: send rich individual expandable summary notifications
      freshItems.forEach((item, idx) => {
        const payload = buildNewsNotificationPayload(item);
        notifications.push({
          id: baseId + idx + 1,
          channelId: NEWS_CHANNEL_ID,
          title: payload.title,
          body: payload.body,
          largeBody: payload.largeBody,
          schedule: { at: new Date(Date.now() + 600 + idx * 400) },
          extra: { tab: 'news', newsKey: getItemKey(item) }
        });
      });
    } else {
      // 3+ new stories: consolidate into 1 clean multi-line digest
      const top = freshItems[0];
      const digestLines = freshItems.slice(0, 4).map((item, idx) => {
        const t = item.title_zh || item.title || '';
        const c = (item.takeaway || item.summary_zh || '').trim();
        return `${idx + 1}. ${t}${c ? `：${c}` : ''}`;
      });
      notifications.push({
        id: baseId + 1,
        channelId: NEWS_CHANNEL_ID,
        title: `最新大事摘要（新增 ${freshItems.length} 条）`,
        body: `${top.title_zh || top.title}${top.takeaway ? ` — ${top.takeaway}` : ''}`,
        largeBody: digestLines.join('\n'),
        schedule: { at: new Date(Date.now() + 600) },
        extra: { tab: 'news' }
      });
    }

    if (notifications.length > 0) {
      await LocalNotifications.schedule({ notifications });
    }
    localStorage.setItem(NEWS_NOTIFIED_KEYS_STORAGE_KEY, JSON.stringify(nextSeen));
  } catch (err) {
    console.warn('News LocalNotification error:', err);
  }
}

export async function sendTestNotification(sampleNewsItem = null) {
  if (!Capacitor.isNativePlatform()) {
    return { ok: false, message: '请在安卓手机上安装 APK 后测试系统弹窗通知。' };
  }
  try {
    const granted = await ensurePermission();
    if (!granted) {
      return {
        ok: false,
        message: '通知权限未开启，请在小米「设置 → 应用管理 → marcobubble → 通知管理」中打开允许通知与悬浮通知。'
      };
    }

    const payload = sampleNewsItem
      ? buildNewsNotificationPayload(sampleNewsItem)
      : {
          title: '【大事摘要测试】marcobubble 新闻推送正常',
          body: '下拉展开通知可直接阅读核心结论与关键数据。',
          largeBody:
            '结论：重要财经大事更新时会自动推送中文摘要，点击通知直接跳到「大事」页。\n数据：支持小米 HyperOS 悬浮横幅与长文本展开阅读。'
        };

    await LocalNotifications.schedule({
      notifications: [
        {
          id: Math.floor(Date.now() % 2147483647),
          channelId: NEWS_CHANNEL_ID,
          title: payload.title,
          body: payload.body,
          largeBody: payload.largeBody,
          schedule: { at: new Date(Date.now() + 400) },
          extra: { tab: 'news' }
        }
      ]
    });
    return { ok: true, message: '已发送新闻摘要测试通知，请留意顶部横幅（可下拉展开阅读摘要）。' };
  } catch (err) {
    return { ok: false, message: `发送失败：${err.message}` };
  }
}
