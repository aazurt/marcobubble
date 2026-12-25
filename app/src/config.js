export const APP_VERSION = '4.0.1';

const BASE_PAGES_URL =
  import.meta.env.VITE_DATA_BASE_URL ||
  import.meta.env.VITE_PAGES_BASE_URL ||
  'https://aazurt.github.io/marcobubble';

export const DATA_URL =
  import.meta.env.VITE_DATA_URL || `${BASE_PAGES_URL}/dashboard_data.enc`;

export const NEWS_URL =
  import.meta.env.VITE_NEWS_URL || `${BASE_PAGES_URL}/news_data.enc`;

export const VERSION_URL =
  import.meta.env.VITE_VERSION_URL || `${BASE_PAGES_URL}/version.json`;

export const NOTIFICATION_STORAGE_KEY = 'macrobubble_notified_updated_at';
export const NEWS_NOTIFIED_KEYS_STORAGE_KEY = 'macrobubble_notified_news_keys';
export const NOTIFICATION_PREFS_STORAGE_KEY = 'macrobubble_notification_prefs';
export const ACCESS_KEY_STORAGE_KEY = 'macrobubble_access_key';
