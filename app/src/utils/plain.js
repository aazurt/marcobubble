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

function fmtAssetEvidence(asset) {
  if (!asset) return '';
  const score = Math.round(Number(asset.bubble_score ?? 0));
  const dev = Number(asset.ma200_dev ?? 0);
  const sign = dev >= 0 ? '+' : '';
  return `${asset.name} ${score}分（较均线 ${sign}${dev.toFixed(1)}%）`;
}

export function evaluateCrossSignals(data) {
  if (!data) return [];

  if (Array.isArray(data.cross_signals) && data.cross_signals.length > 0) {
    return data.cross_signals.map((sig) => ({
      ...sig,
      color: TONE_COLORS[sig.tone] || TONE_COLORS.warm
    }));
  }

  const macroScore = Number(data?.macro_pulse?.score ?? 50);
  const assets = Array.isArray(data?.world_bubble) ? data.world_bubble : [];
  const bySymbol = Object.fromEntries(assets.map((a) => [a.symbol, a]));

  const wti = bySymbol['CL=F'];
  const brent = bySymbol['BZ=F'];
  const ng = bySymbol['NG=F'];
  const copper = bySymbol['HG=F'];
  const gold = bySymbol['GLD'];
  const bond = bySymbol['ZN=F'];
  const spy = bySymbol['SPY'];
  const qqq = bySymbol['QQQ'];

  const scoreOf = (a) => (a && typeof a.bubble_score === 'number' ? a.bubble_score : null);
  const devOf = (a) => (a && typeof a.ma200_dev === 'number' ? a.ma200_dev : null);

  const signals = [];

  // 1. 滞胀 / 二次通胀警报：原油冲高 + 美债期货偏弱（利率飙升）
  const oilHot =
    (scoreOf(wti) !== null && scoreOf(wti) >= 65) ||
    (scoreOf(brent) !== null && scoreOf(brent) >= 65);
  const bondWeak = scoreOf(bond) !== null && scoreOf(bond) <= 40;
  if (oilHot && bondWeak) {
    const oilRef = (scoreOf(brent) ?? -1) >= (scoreOf(wti) ?? -1) ? brent : wti;
    signals.push({
      id: 'stagflation',
      tone: 'hot',
      color: TONE_COLORS.hot,
      tag: '滞胀警报',
      title: '油价和利率一起往上冲',
      summary: '能源变贵、借钱也变贵，股市和普通消费承压，别轻易追高。',
      evidence: [fmtAssetEvidence(oilRef), fmtAssetEvidence(bond)].filter(Boolean)
    });
  }

  // 2. 能源剧烈波动警报：原油/天然气过热或大幅偏离200日均线
  const energyList = [wti, brent, ng].filter(Boolean);
  const energyExtreme = energyList.filter(
    (a) => (scoreOf(a) ?? 0) >= 75 || (devOf(a) ?? 0) >= 20
  );
  if (energyExtreme.length > 0) {
    signals.push({
      id: 'energy_shock',
      tone: 'hot',
      color: TONE_COLORS.hot,
      tag: '能源异动',
      title: '能源价格冲得太猛了',
      summary: '原油或天然气远高于常年均价，可能推高物价并压缩降息空间。',
      evidence: energyExtreme.map(fmtAssetEvidence)
    });
  }

  // 3. 高危背离：钱在收紧，美股却还在高位
  const usEquityHot =
    (scoreOf(spy) !== null && scoreOf(spy) >= 70) ||
    (scoreOf(qqq) !== null && scoreOf(qqq) >= 70);
  if (macroScore < 45 && usEquityHot) {
    const hotUs = [spy, qqq].filter((a) => (scoreOf(a) ?? 0) >= 70);
    signals.push({
      id: 'liquidity_divergence',
      tone: 'hot',
      color: TONE_COLORS.hot,
      tag: '高危背离',
      title: '钱在收紧，美股却还在高位',
      summary: '市场上的钱没变多，但美股已经偏贵，小心随时补跌。',
      evidence: [`宏观流动性 ${Math.round(macroScore)}分`, ...hotUs.map(fmtAssetEvidence)]
    });
  }

  // 4. 避险模式开启：黄金或美债走强 + 铜或股市走弱
  const safeHavenStrong =
    (scoreOf(gold) !== null && scoreOf(gold) >= 60) ||
    (scoreOf(bond) !== null && scoreOf(bond) >= 60);
  const growthWeak =
    (scoreOf(copper) !== null && scoreOf(copper) <= 40) ||
    (scoreOf(spy) !== null && scoreOf(spy) <= 40 && scoreOf(qqq) !== null && scoreOf(qqq) <= 40);
  if (safeHavenStrong && growthWeak) {
    const strongRefs = [gold, bond].filter((a) => (scoreOf(a) ?? 0) >= 60);
    const weakRefs = [copper, spy, qqq].filter((a) => scoreOf(a) !== null && scoreOf(a) <= 40);
    signals.push({
      id: 'risk_off',
      tone: 'warm',
      color: TONE_COLORS.warm,
      tag: '避险升温',
      title: '大资金正在躲进避险资产',
      summary: '黄金或美债走强，而铜和股市偏弱，说明市场在担心经济降温。',
      evidence: [...strongRefs.slice(0, 1), ...weakRefs.slice(0, 2)].map(fmtAssetEvidence)
    });
  }

  // 5. 顺风窗口：钱松 + 核心资产便宜
  const cheapCore = assets.filter(
    (a) =>
      ['美股', 'A股', '港股', '日股', '商品'].includes(a.category) &&
      scoreOf(a) !== null &&
      scoreOf(a) <= 30
  );
  if (macroScore >= 60 && cheapCore.length > 0) {
    signals.push({
      id: 'tailwind_resonance',
      tone: 'cold',
      color: TONE_COLORS.cold,
      tag: '顺风窗口',
      title: '钱松又有便宜货，可以慢慢买',
      summary: '大环境水龙头开着，又有核心资产在低位，适合分批布局。',
      evidence: [`宏观流动性 ${Math.round(macroScore)}分`, ...cheapCore.slice(0, 2).map(fmtAssetEvidence)]
    });
  }

  // 6. 顺周期转暖：铜 + 标普同步走强且无滞胀
  if (
    !oilHot &&
    macroScore >= 50 &&
    scoreOf(copper) !== null &&
    scoreOf(copper) >= 65 &&
    scoreOf(spy) !== null &&
    scoreOf(spy) >= 60
  ) {
    signals.push({
      id: 'reflation',
      tone: 'cool',
      color: TONE_COLORS.cool,
      tag: '经济转暖',
      title: '实体和股市一起转暖',
      summary: '铜价和股市同步走强，说明全球制造业和赚钱预期都在回暖。',
      evidence: [fmtAssetEvidence(copper), fmtAssetEvidence(spy)]
    });
  }

  return signals;
}

export function relativeTime(ts, fallback = '') {
  const seconds = Date.now() / 1000 - Number(ts);
  if (!ts || !Number.isFinite(seconds)) return fallback;
  if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))}分钟前`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)}小时前`;
  return `${Math.round(seconds / 86400)}天前`;
}
