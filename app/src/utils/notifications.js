import { Capacitor } from '@capacitor/core';
import { LocalNotifications } from '@capacitor/local-notifications';
import { NOTIFICATION_STORAGE_KEY } from '../config';

/**
 * Evaluate alert conditions:
 * - Macro Pulse score <= 30
 * - Any asset bubble_score >= 75 (过热) or <= 25 (低估)
 */
export function evaluateAlerts(data) {
  if (!data) return [];
  const alerts = [];

  const macroScore = data?.macro_pulse?.score;
  if (typeof macroScore === 'number' && macroScore <= 30) {
    alerts.push({
      type: 'macro',
      level: 'danger',
      label: `宏观紧缩警报`,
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

/**
 * Trigger an Android local notification once per unique `updated_at` batch.
 */
export async function maybeSendLocalNotification(data, alerts) {
  if (!data?.updated_at || !alerts || alerts.length === 0) return;

  try {
    const lastNotified = localStorage.getItem(NOTIFICATION_STORAGE_KEY);
    if (lastNotified === data.updated_at) {
      return;
    }

    if (!Capacitor.isNativePlatform()) {
      // Web preview: still record deduplication marker only when native runs
      return;
    }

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
