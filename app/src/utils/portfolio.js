const PORTFOLIO_STORAGE_KEY = 'macrobubble_portfolio_v1';
const CUSTOM_ALERTS_STORAGE_KEY = 'macrobubble_custom_alerts_v1';

export const PORTFOLIO_BUCKETS = [
  { id: 'cash', label: '现金 / 存款 / 货基', symbols: [] },
  { id: 'us', label: '美股（标普/纳指）', symbols: ['SPY', 'QQQ'] },
  { id: 'cn', label: 'A股 / 港股', symbols: ['ASHR', '3033.HK'] },
  { id: 'jp', label: '日股', symbols: ['EWJ'] },
  { id: 'gold', label: '黄金 / 白银', symbols: ['GLD', 'SI=F'] },
  { id: 'commodity', label: '原油 / 能源 / 铜', symbols: ['CL=F', 'BZ=F', 'HG=F', 'NG=F'] },
  { id: 'btc', label: '比特币', symbols: ['BTC-USD'] }
];

export function loadPortfolio() {
  try {
    const raw = localStorage.getItem(PORTFOLIO_STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

export function savePortfolio(alloc) {
  try {
    localStorage.setItem(PORTFOLIO_STORAGE_KEY, JSON.stringify(alloc || {}));
  } catch {
    // Ignore quota errors
  }
}

export function evaluatePortfolioHealth(alloc, worldBubble = [], macroScore = 50) {
  if (!alloc || typeof alloc !== 'object') return null;
  const entries = PORTFOLIO_BUCKETS.map((b) => ({
    ...b,
    pct: Math.max(0, Number(alloc[b.id] || 0))
  })).filter((b) => b.pct > 0);

  const total = entries.reduce((sum, e) => sum + e.pct, 0);
  if (total <= 0) return null;

  const bySym = Object.fromEntries((worldBubble || []).map((a) => [a.symbol, a]));
  let hotWeight = 0;
  let cheapWeight = 0;
  let cashWeight = 0;

  const breakdown = entries.map((e) => {
    const normPct = Math.round((e.pct / total) * 100);
    if (e.id === 'cash') {
      cashWeight += normPct;
      return { ...e, normPct, avgScore: null, status: '防御垫' };
    }
    const matched = e.symbols.map((s) => bySym[s]).filter(Boolean);
    const avgScore =
      matched.length > 0
        ? matched.reduce((acc, a) => acc + Number(a.bubble_score ?? 50), 0) / matched.length
        : 50;
    let status = '正常';
    if (avgScore >= 60) {
      hotWeight += normPct;
      status = avgScore >= 75 ? '太贵' : '偏贵';
    } else if (avgScore <= 40) {
      cheapWeight += normPct;
      status = avgScore <= 25 ? '便宜' : '偏便宜';
    }
    return { ...e, normPct, avgScore: Math.round(avgScore), status };
  });

  let tone = 'ok';
  let headline = '仓位结构均衡，按计划持有即可';
  let tip = `偏贵资产占 ${hotWeight}%，便宜资产占 ${cheapWeight}%，现金防御垫 ${cashWeight}%。`;

  if (hotWeight >= 50 && cashWeight < 20) {
    tone = 'hot';
    headline = '偏贵仓位过重且现金偏薄，建议逐步止盈';
  } else if (hotWeight >= 45 && macroScore < 45) {
    tone = 'hot';
    headline = '钱偏紧且手里偏贵资产较多，注意防守';
  } else if (hotWeight >= 45) {
    tone = 'warm';
    headline = '近半仓位在偏贵区间，别再追高加仓';
  } else if (cashWeight >= 40 && cheapWeight >= 20) {
    tone = 'cold';
    headline = '现金充足且有便宜资产，可分批慢慢买';
  } else if (cheapWeight >= 45) {
    tone = 'cool';
    headline = '主力仓位处于低估区，拿住别被震出去';
  }

  return {
    total,
    hotWeight,
    cheapWeight,
    cashWeight,
    tone,
    headline,
    tip,
    breakdown
  };
}

export function loadCustomAlerts() {
  try {
    const raw = localStorage.getItem(CUSTOM_ALERTS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function saveCustomAlerts(rules) {
  try {
    localStorage.setItem(CUSTOM_ALERTS_STORAGE_KEY, JSON.stringify(rules || []));
  } catch {
    // Ignore quota errors
  }
}

export function evaluateCustomAlerts(worldBubble = []) {
  const rules = loadCustomAlerts();
  if (!rules.length || !Array.isArray(worldBubble) || !worldBubble.length) return [];

  const bySym = Object.fromEntries(worldBubble.map((a) => [a.symbol, a]));
  const hits = [];

  for (const r of rules) {
    const asset = bySym[r.symbol];
    if (!asset) continue;
    const score = Number(asset.bubble_score ?? 50);
    const price = Number(asset.price ?? 0);
    const target = Number(r.targetPrice ?? 0);

    if (r.type === 'cheap' && score <= 25) {
      hits.push({
        id: r.id,
        type: 'custom',
        level: 'opportunity',
        label: `【自定义提醒】${asset.name}已跌入便宜区（${Math.round(score)}分）`
      });
    } else if (r.type === 'hot' && score >= 75) {
      hits.push({
        id: r.id,
        type: 'custom',
        level: 'danger',
        label: `【自定义提醒】${asset.name}已涨入太贵区（${Math.round(score)}分）`
      });
    } else if (r.type === 'price_above' && target > 0 && price >= target) {
      hits.push({
        id: r.id,
        type: 'custom',
        level: 'warning',
        label: `【价格突破】${asset.name}已涨到 ${price}（目标 ≥ ${target}）`
      });
    } else if (r.type === 'price_below' && target > 0 && price <= target) {
      hits.push({
        id: r.id,
        type: 'custom',
        level: 'opportunity',
        label: `【价格跌破】${asset.name}已跌到 ${price}（目标 ≤ ${target}）`
      });
    }
  }

  return hits;
}
