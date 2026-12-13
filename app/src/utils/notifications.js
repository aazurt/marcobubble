import { Capacitor } from '@capacitor/core';
import { LocalNotifications } from '@capacitor/local-notifications';
import { NOTIFICATION_STORAGE_KEY } from '../config';

const ALERT_CHANNEL_ID = 'macrobubble_alerts_high';

/**
 * Create a high-importance Android notification channel so Xiaomi HyperOS / MIUI
 * displays heads-up floating banners instead of silently folding notifications.
 */
export async function ensureNotificationChannel() {
  if (!Capacitor.isNativePlatform()) return;
  try {
    await LocalNotifications.createChannel({
      id: ALERT_CHANNEL_ID,
      name: '异动高优警报',
      description: '宏观紧缩或资产过热/低估时的即时弹窗提醒',
      importance: 5, // IMPORTANCE_HIGH -> heads-up banner on Android / HyperOS
      visibility: 1, // PUBLIC
      vibration: true,
      lights: true
    });
  } catch (err) {
    console.warn('createChannel warning:', err);
  }
}

export function evaluateAlerts(data) {
  if (!data) return [];
  const alerts = [];

  const macroScore = data?.macro_pulse?.score;
  if (typeof macroScore === 'number' && macroScore <= 30) {
    alerts.push({
      type: 'macro',
      level: 'danger',
      label: '宏观紧缩警报',
      detail: `宏观脉搏仅 ${macroScore.toFixed(1)} 分（≤30）`
    });
  }

  const assets = Array.isArray(data?.world_bubble) ? data.world_bubble : [];
  for (const asset of assets) {
    if (typeof asset.bubble_score !== 'number') continue;
    if (asset.bubble_score >= 75) {
      alerts.push({
        type: 'overheat',
        level: 'danger',
        label: `${asset.name} (${asset.symbol}) 过热`,
        detail: `泡沫分 ${asset.bubble_score.toFixed(1)}（≥75）`
      });
    } else if (asset.bubble_score <= 25) {
      alerts.push({
        type: 'undervalued',
        level: 'opportunity',
        label: `${asset.name} (${asset.symbol}) 低估`,
        detail: `泡沫分 ${asset.bubble_score.toFixed(1)}（≤25）`
      });
    }
  }

  return alerts;
}

export async function maybeSendLocalNotification(data, alerts) {
  if (!data?.updated_at || !alerts || alerts.length === 0) return;

  try {
    const lastNotified = localStorage.getItem(NOTIFICATION_STORAGE_KEY);
    if (lastNotified === data.updated_at) {
      return;
    }

    if (!Capacitor.isNativePlatform()) {
      return;
    }

    await ensureNotificationChannel();
    let perm = await LocalNotifications.checkPermissions();
    if (perm.display !== 'granted') {
      perm = await LocalNotifications.requestPermissions();
    }
    if (perm.display !== 'granted') {
      return;
    }

    const summaryLines = alerts.map((a) => `${a.label}：${a.detail}`);
    await LocalNotifications.schedule({
      notifications: [
        {
          id: Math.floor(Date.now() % 2147483647),
          channelId: ALERT_CHANNEL_ID,
          title: `MacroBubble 异动提醒 (${alerts.length}项)`,
          body: summaryLines.join('；'),
          schedule: { at: new Date(Date.now() + 500) },
          extra: { updated_at: data.updated_at }
        }
      ]
    });

    localStorage.setItem(NOTIFICATION_STORAGE_KEY, data.updated_at);
  } catch (err) {
    console.warn('LocalNotification error:', err);
  }
}

export async function sendTestNotification() {
  if (!Capacitor.isNativePlatform()) {
    return { ok: false, message: '请在安卓手机上安装 APK 后测试系统弹窗通知。' };
  }
  try {
    await ensureNotificationChannel();
    let perm = await LocalNotifications.checkPermissions();
    if (perm.display !== 'granted') {
      perm = await LocalNotifications.requestPermissions();
    }
    if (perm.display !== 'granted') {
      return {
        ok: false,
        message: '通知权限未开启，请在小米「设置 → 应用管理 → MacroBubble → 通知管理」中打开允许通知与悬浮通知。'
      };
    }
    await LocalNotifications.schedule({
      notifications: [
        {
          id: Math.floor(Date.now() % 2147483647),
          channelId: ALERT_CHANNEL_ID,
          title: 'MacroBubble 通知测试成功',
          body: '如看到横幅弹窗，说明小米悬浮通知已正常工作！',
          schedule: { at: new Date(Date.now() + 400) }
        }
      ]
    });
    return { ok: true, message: '已发送测试通知，请留意顶部横幅。' };
  } catch (err) {
    return { ok: false, message: `发送失败：${err.message}` };
  }
}
