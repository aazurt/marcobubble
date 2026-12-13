export function compareSemver(a, b) {
  const pa = String(a || '0.0.0').replace(/^v/i, '').split('.').map(Number);
  const pb = String(b || '0.0.0').replace(/^v/i, '').split('.').map(Number);
  for (let i = 0; i < 3; i += 1) {
    const diff = (pa[i] || 0) - (pb[i] || 0);
    if (diff !== 0) return diff;
  }
  return 0;
}

export async function checkForAppUpdate(currentVersion, versionUrl) {
  const sep = versionUrl.includes('?') ? '&' : '?';
  const res = await fetch(`${versionUrl}${sep}t=${Date.now()}`, {
    cache: 'no-store'
  });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  const remote = await res.json();
  const hasUpdate = compareSemver(remote.version, currentVersion) > 0;
  return {
    hasUpdate,
    latestVersion: remote.version || currentVersion,
    apkUrl: remote.apk_url || '',
    releaseNotes: remote.release_notes || '',
    updatedAt: remote.updated_at || ''
  };
}
