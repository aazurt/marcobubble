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

const PORTFOLIO_PLAN_STORAGE_KEY = 'macrobubble_portfolio_plan_v1';

export function loadPortfolioPlan() {
  try {
    const raw = localStorage.getItem(PORTFOLIO_PLAN_STORAGE_KEY);
    if (!raw) return { targetAlloc: {}, monthlyContribution: 0, bulletPoolPct: 0, lastRebalanceDate: '' };
    const parsed = JSON.parse(raw);
    return {
      targetAlloc: parsed?.targetAlloc && typeof parsed.targetAlloc === 'object' ? parsed.targetAlloc : {},
      monthlyContribution: Math.max(0, Number(parsed?.monthlyContribution || 0)),
      bulletPoolPct: Math.max(0, Math.min(100, Number(parsed?.bulletPoolPct || 0))),
      lastRebalanceDate: typeof parsed?.lastRebalanceDate === 'string' ? parsed.lastRebalanceDate : ''
    };
  } catch {
    return { targetAlloc: {}, monthlyContribution: 0, lastRebalanceDate: '' };
  }
}

export function savePortfolioPlan(plan) {
  try {
    localStorage.setItem(PORTFOLIO_PLAN_STORAGE_KEY, JSON.stringify(plan || {}));
  } catch {
    // Ignore quota errors
  }
}

function normalizeAlloc(alloc) {
  const raw = PORTFOLIO_BUCKETS.map((b) => ({
    id: b.id,
    label: b.label,
    val: Math.max(0, Number(alloc?.[b.id] || 0))
  }));
  const sum = raw.reduce((acc, x) => acc + x.val, 0);
  if (sum <= 0) return {};
  return Object.fromEntries(raw.map((x) => [x.id, (x.val / sum) * 100]));
}

export function evaluateRebalancePlan(currentAlloc, targetAlloc, options = {}) {
  const curNorm = normalizeAlloc(currentAlloc);
  const tgtNorm = normalizeAlloc(targetAlloc);
  if (Object.keys(curNorm).length === 0 || Object.keys(tgtNorm).length === 0) {
    return null;
  }

  const monthlyContribution = Math.max(0, Number(options.monthlyContribution || 0));
  const now = options.now instanceof Date ? options.now : new Date();
  let inCooldown = false;
  let cooldownDaysLeft = 0;
  if (options.lastRebalanceDate) {
    const lastTs = Date.parse(options.lastRebalanceDate);
    if (Number.isFinite(lastTs)) {
      const daysSince = Math.floor((now.getTime() - lastTs) / 86400000);
      if (daysSince >= 0 && daysSince < 90) {
        inCooldown = true;
        cooldownDaysLeft = 90 - daysSince;
      }
    }
  }

  const items = PORTFOLIO_BUCKETS.map((b) => {
    const currentPct = Number((curNorm[b.id] || 0).toFixed(1));
    const targetPct = Number((tgtNorm[b.id] || 0).toFixed(1));
    const diffPct = Number((currentPct - targetPct).toFixed(1));
    if (currentPct === 0 && targetPct === 0) return null;

    let triggered = false;
    let bandRule = '';
    if (targetPct >= 20) {
      triggered = Math.abs(diffPct) >= 5.0;
      bandRule = '大类 ±5% 绝对阈值';
    } else if (targetPct > 0) {
      triggered = Math.abs(diffPct) / targetPct >= 0.25;
      bandRule = '小类 ±25% 相对阈值';
    } else if (currentPct >= 5.0) {
      triggered = true;
      bandRule = '非目标仓位超 5%';
    }

    const direction = diffPct > 0.5 ? 'overweight' : diffPct < -0.5 ? 'underweight' : 'balanced';
    return {
      id: b.id,
      label: b.label.split('（')[0],
      currentPct,
      targetPct,
      diffPct,
      triggered,
      direction,
      bandRule
    };
  }).filter(Boolean);

  const triggeredItems = items.filter((i) => i.triggered);
  const needsRebalance = triggeredItems.length > 0;

  // Cash-flow first: allocate monthlyContribution proportionally to underweight deficits
  const underweight = items.filter((i) => i.diffPct < -0.5);
  const totalDeficit = underweight.reduce((s, i) => s + Math.abs(i.diffPct), 0);
  const cashflowPlan = [];
  if (monthlyContribution > 0 && totalDeficit > 0) {
    let remaining = monthlyContribution;
    underweight.forEach((item, idx) => {
      const share =
        idx === underweight.length - 1
          ? remaining
          : Math.round((Math.abs(item.diffPct) / totalDeficit) * monthlyContribution);
      remaining = Math.max(0, remaining - share);
      if (share > 0) {
        cashflowPlan.push({
          id: item.id,
          label: item.label,
          amount: share,
          gapPct: Number(Math.abs(item.diffPct).toFixed(1))
        });
      }
    });
  }

  let headline = '各资产偏离度在 5/25 安全带内，无需折腾';
  if (inCooldown) {
    headline = `处于 90 天冷静期内（剩余 ${cooldownDaysLeft} 天），优先用新资金补仓即可`;
  } else if (needsRebalance) {
    const overNames = triggeredItems
      .filter((i) => i.direction === 'overweight')
      .map((i) => i.label);
    const underNames = triggeredItems
      .filter((i) => i.direction === 'underweight')
      .map((i) => i.label);
    if (monthlyContribution > 0 && underNames.length > 0) {
      headline = `触发 5/25 偏离：新定投优先补买 ${underNames.join('、')}`;
    } else if (overNames.length > 0) {
      headline = `触发 5/25 偏离：${overNames.join('、')} 超配偏高，可按纪律抽肥补瘦`;
    } else {
      headline = `触发 5/25 偏离：${underNames.join('、')} 低配较多，可分批补齐`;
    }
  }

  return {
    needsRebalance,
    inCooldown,
    cooldownDaysLeft,
    headline,
    items,
    triggeredItems,
    cashflowPlan,
    disclaimer: '以上按 5/25 公开纪律本地算账，仅供个人记录参考，不构成投资建议。'
  };
}

export function evaluateDefenseCushion(stockBondCorr) {
  if (!stockBondCorr) return null;
  const corr = Number(stockBondCorr.corr_126d ?? 0);
  const regime = stockBondCorr.regime || '';
  if (regime === 'airbag_failed' || corr > 0.30) {
    return {
      mode: 'inflation_defense',
      tone: 'hot',
      headline: '股债同跌期：防御垫宜倾向短债/货基 + 5%~10% 黄金',
      detail: `126日股债相关性 ${corr >= 0 ? '+' : ''}${corr.toFixed(2)}，长债对冲股市下跌的效果明显减弱，防御仓位宜缩短久期并保留少量黄金分散通胀冲击。`
    };
  }
  if (regime === 'airbag_ok' || corr < -0.20) {
    return {
      mode: 'deflation_defense',
      tone: 'cold',
      headline: '股债跷跷板有效：中长债 + 现金可正常兜底',
      detail: `126日股债相关性 ${corr.toFixed(2)}，传统股债负相关正常运作，国债防御垫仍能对冲股市回撤。`
    };
  }
  return {
    mode: 'balanced_defense',
    tone: 'ok',
    headline: '股债对冲偏钝化：防御垫以短债/货基为主更稳妥',
    detail: `126日股债相关性 ${corr >= 0 ? '+' : ''}${corr.toFixed(2)}，处于中性过渡区，防御垫宜优先流动性好的短债或货币基金。`
  };
}

export function evaluateBoundedDca(worldBubbleScore, options = {}) {
  const score = Number(worldBubbleScore ?? 50);
  const monthlyContribution = Math.max(0, Number(options.monthlyContribution || 0));
  const bulletPoolPct = Math.max(0, Number(options.bulletPoolPct || 0));
  const bulletCapPct = Math.max(5, Number(options.bulletCapPct || 20));

  let rawMultiplier = 1.0;
  let zone = '合理区';
  if (score <= 25) {
    rawMultiplier = 1.4;
    zone = '便宜区';
  } else if (score <= 40) {
    rawMultiplier = 1.2;
    zone = '偏便宜';
  } else if (score <= 70) {
    rawMultiplier = 1.0;
    zone = '合理区';
  } else if (score <= 85) {
    rawMultiplier = 0.8;
    zone = '偏贵区';
  } else {
    rawMultiplier = 0.7;
    zone = '泡沫区';
  }

  let multiplier = rawMultiplier;
  let cappedAtLimit = false;
  if (rawMultiplier < 1.0 && bulletPoolPct >= bulletCapPct) {
    multiplier = 1.0;
    cappedAtLimit = true;
  }

  const investAmount = Math.round(monthlyContribution * multiplier);
  const toBulletPool =
    multiplier < 1.0 ? Math.max(0, monthlyContribution - investAmount) : 0;
  const fromBulletPool =
    multiplier > 1.0 ? Math.max(0, investAmount - monthlyContribution) : 0;

  let headline = `本月定投系数 ${multiplier.toFixed(1)}x（${zone}）`;
  if (cappedAtLimit) {
    headline = `备用子弹池已达 ${bulletCapPct}% 上限，防踏空自动恢复 1.0x 定投`;
  } else if (multiplier > 1.0) {
    headline = `${zone}：本月定投可按 ${multiplier.toFixed(1)}x 执行（动用部分备用子弹）`;
  } else if (multiplier < 1.0) {
    headline = `${zone}：本月定投缩至 ${multiplier.toFixed(1)}x，余下存入备用子弹池`;
  }

  return {
    multiplier,
    zone,
    cappedAtLimit,
    investAmount,
    toBulletPool,
    fromBulletPool,
    headline
  };
}

export function evaluateMonthlyBrake(worldBubble = [], macroScore = 50) {
  const list = Array.isArray(worldBubble) ? worldBubble : [];
  const core = list.filter((a) => ['美股', 'A股', '港股', '日股'].includes(a.category) || a.symbol === 'SPY');
  const pool = core.length > 0 ? core : list;
  if (pool.length === 0) return null;

  const macro = Number(macroScore ?? 50);
  const redAssets = pool.filter((a) => a.sma10m?.below_buffer && macro < 35);
  if (redAssets.length > 0) {
    return {
      level: 'red',
      tone: 'hot',
      label: '红灯刹车',
      headline: `月末 10 月均线红灯：${redAssets.map((a) => a.name).slice(0, 2).join('、')} 跌破生命线且宏观偏紧`,
      note: '按月末收盘纪律可评估再降 5%–10% 风险敞口转入防御垫（仅月末收盘判定，盘中不频繁操作）。'
    };
  }

  const orangeAssets = pool.filter((a) => Number(a.bubble_score ?? 50) > 75 && a.sma10m?.below_buffer);
  if (orangeAssets.length > 0) {
    return {
      level: 'orange',
      tone: 'warm',
      label: '橙灯止盈',
      headline: `月末 10 月均线橙灯：${orangeAssets.map((a) => a.name).slice(0, 2).join('、')} 偏贵且跌破 10 月线缓冲`,
      note: '按纪律可将超配利润减回基准权重，仅每月最后一个交易日收盘判定。'
    };
  }

  const yellowAssets = pool.filter((a) => Number(a.bubble_score ?? 50) > 80 && !a.sma10m?.below_buffer);
  if (yellowAssets.length > 0) {
    return {
      level: 'yellow',
      tone: 'warm',
      label: '黄灯观察',
      headline: `10 月均线黄灯：${yellowAssets.map((a) => a.name).slice(0, 2).join('、')} 偏贵但趋势仍在生命线上`,
      note: '不必急着空仓下车，继续持有并配合 5/25 再平衡与 0.7x 定投缩量。'
    };
  }

  return {
    level: 'green',
    tone: 'cold',
    label: '绿灯巡航',
    headline: '月末 10 月均线刹车未触发，按原定投纪律持有即可',
    note: '仅每月最后一个交易日收盘判定，避免日常噪音反复交易。'
  };
}
