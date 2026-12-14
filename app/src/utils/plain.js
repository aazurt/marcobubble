const TONE_COLORS = {
  hot: '#ef4444',
  warm: '#f59e0b',
  ok: '#38bdf8',
  cool: '#2dd4bf',
  cold: '#10b981'
};

function toned(word, tone) {
  return { word, tone, color: TONE_COLORS[tone] };
}

export function assetTemp(score) {
  const s = Number(score);
  if (s >= 75) return toned('太贵', 'hot');
  if (s >= 60) return toned('偏贵', 'warm');
  if (s > 40) return toned('正常', 'ok');
  if (s > 25) return toned('偏便宜', 'cool');
  return toned('便宜', 'cold');
}

export function moneyTemp(score) {
  const s = Number(score);
  if (s >= 65) return toned('很松', 'cold');
  if (s >= 50) return toned('偏松', 'cool');
  if (s >= 35) return toned('偏紧', 'warm');
  return toned('很紧', 'hot');
}

const INDICATOR_PLAIN = {
  net_liquidity: { name: '美联储放水', words: ['在抽水', '不多不少', '在放水'] },
  nfci: { name: '借钱难不难', words: ['难借', '一般', '好借'] },
  dfii10: { name: '利率高不高', words: ['偏高', '中等', '偏低'] },
  dxy: { name: '美元强不强', words: ['偏强', '中等', '偏弱'] }
};

export function indicatorPlain(item) {
  const score = Number(item?.score ?? 50);
  const level = score >= 65 ? 2 : score >= 35 ? 1 : 0;
  const plain = INDICATOR_PLAIN[item?.id];
  return {
    name: plain?.name || item?.name || '',
    word: (plain?.words || ['偏紧', '中性', '偏松'])[level],
    effect: ['对市场不利', '影响不大', '对市场有利'][level],
    color: [TONE_COLORS.hot, TONE_COLORS.warm, TONE_COLORS.cold][level]
  };
}

function buildHeadline(score, hasHot, hasCheap) {
  if (score < 35) {
    if (hasHot) return '钱紧又贵，先防守';
    return hasCheap ? '钱紧，便宜货慢慢买' : '钱紧，少动多看';
  }
  if (score >= 65) {
    if (hasHot) return '钱多，但别追太贵的';
    return hasCheap ? '钱多又便宜，可以买' : '钱多，安心拿着';
  }
  if (hasHot && hasCheap) return '贵的别追，便宜的分批买';
  if (hasHot) return '有的太贵了，别追高';
  if (hasCheap) return '有便宜货，可以分批买';
  return score < 50 ? '钱偏紧，拿着别加仓' : '不贵不便宜，拿着别动';
}

export function buildVerdict(data) {
  const score = Number(data?.macro_pulse?.score ?? 50);
  const assets = Array.isArray(data?.world_bubble) ? data.world_bubble : [];
  const hot = assets.filter((a) => Number(a.bubble_score) >= 75).map((a) => a.name);
  const cheap = assets.filter((a) => Number(a.bubble_score) <= 25).map((a) => a.name);

  let price = toned('都正常', 'ok');
  if (hot.length && cheap.length) price = toned('有贵有便宜', 'warm');
  else if (hot.length) price = toned(`${hot.length}个太贵`, 'hot');
  else if (cheap.length) price = toned(`${cheap.length}个便宜`, 'cold');

  return {
    headline: buildHeadline(score, hot.length > 0, cheap.length > 0),
    money: moneyTemp(score),
    price,
    hot,
    cheap
  };
}

export function relativeTime(ts, fallback = '') {
  const seconds = Date.now() / 1000 - Number(ts);
  if (!ts || !Number.isFinite(seconds)) return fallback;
  if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))}分钟前`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)}小时前`;
  return `${Math.round(seconds / 86400)}天前`;
}
