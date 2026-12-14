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
      name: '重要提醒',
      description: '钱变紧，或者有资产太贵、变便宜时提醒你',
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

    await LocalNotifications.schedule({
      notifications: [
        {
          id: Math.floor(Date.now() % 2147483647),
          channelId: ALERT_CHANNEL_ID,
          title: 'MacroBubble 提醒',
          body: alerts.map((a) => a.label).join('；'),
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
