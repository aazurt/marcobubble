import { Capacitor, registerPlugin } from '@capacitor/core';
import { DATA_URL, NEWS_URL } from '../config';

const BackgroundSync = registerPlugin('BackgroundSync');

export async function syncBackgroundWorkerConfig({
  accessKey = '',
  bgEnabled = true,
  digestEnabled = true
}) {
  if (!Capacitor.isNativePlatform()) return { ok: false, native: false };
  try {
    await BackgroundSync.configure({
      accessKey: accessKey || '',
      newsUrl: NEWS_URL,
      dataUrl: DATA_URL,
      bgEnabled: Boolean(bgEnabled),
      digestEnabled: Boolean(digestEnabled)
    });
    return { ok: true, native: true };
  } catch (err) {
    console.warn('BackgroundSync configure warning:', err);
    return { ok: false, native: true, message: err?.message || '配置失败' };
  }
}

export async function triggerBackgroundCheckNow() {
  if (!Capacitor.isNativePlatform()) {
    return { ok: false, message: '仅在安卓真机上支持后台静默拉取。' };
  }
  try {
    await BackgroundSync.runNow();
    return { ok: true, message: '已触发一次后台静默检查（若有新大事将在数秒内弹窗）。' };
  } catch (err) {
    return { ok: false, message: `触发失败：${err?.message || err}` };
  }
}
