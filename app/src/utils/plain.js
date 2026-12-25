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
  repo_plumbing: { name: '银行现金管道', words: ['偏紧', '顺畅', '很顺畅'] },
  g3_carry: { name: '日元套息稳不稳', words: ['波动大', '一般', '很平稳'] },
  nfci: { name: '借钱难不难', words: ['难借', '一般', '好借'] },
  nfci_core: { name: '信用与杠杆', words: ['在收紧', '一般', '偏宽松'] },
  dfii10: { name: '利率高不高', words: ['偏高', '中等', '偏低'] },
  dxy: { name: '美元强不强', words: ['偏强', '中等', '偏弱'] },
  broad_usd: { name: '广义美元强弱', words: ['偏强', '中等', '偏弱'] },
  yield_curve: { name: '长短期利差', words: ['警戒', '一般', '健康'] }
};

const FUSE_HEADLINES = {
  credit_stress: '警报：企业借钱变贵，信用风险亮红灯',
  vol_inversion: '警报：市场短期恐慌倒挂，波动正在放大',
  repo_freeze: '警报：银行间隔夜美元现金管道出现卡顿',
  jpy_carry_unwind: '警报：日元急涨叠加恐慌，防跨市场踩踏'
};

export function fuseAlertPlain(fuse) {
  if (!fuse) return null;
  const penalty = Number(fuse.penalty ?? 0);
  const id = fuse.id || 'unknown';
  return {
    id,
    title: fuse.title || '尾部风险熔断',
    headline: FUSE_HEADLINES[id] || fuse.title || '警报：宏观尾部风险触发熔断',
    penalty,
    penaltyLabel: `${penalty} 分`,
    plainDesc: fuse.plain_desc || '',
    evidence: Array.isArray(fuse.evidence) ? fuse.evidence : []
  };
}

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

function fmtAssetEvidence(asset) {
  if (!asset) return '';
  const score = Math.round(Number(asset.bubble_score ?? 0));
  const dev = Number(asset.ma200_dev ?? 0);
  const sign = dev >= 0 ? '+' : '';
  return `${asset.name} ${score}分（较均线 ${sign}${dev.toFixed(1)}%）`;
}

export function evaluateCrossSignalsFull(data) {
  if (!data) return { triggered: [], allRules: [] };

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

  const oilHot =
    (scoreOf(wti) !== null && scoreOf(wti) >= 65) ||
    (scoreOf(brent) !== null && scoreOf(brent) >= 65);
  const bondWeak = scoreOf(bond) !== null && scoreOf(bond) <= 40;
  const oilRef = (scoreOf(brent) ?? -1) >= (scoreOf(wti) ?? -1) ? brent : wti;

  const energyList = [wti, brent, ng].filter(Boolean);
  const energyExtreme = energyList.filter(
    (a) => (scoreOf(a) ?? 0) >= 75 || (devOf(a) ?? 0) >= 20
  );

  const usHot = [spy, qqq].filter((a) => (scoreOf(a) ?? 0) >= 70);

  const safeStrong = [gold, bond].filter((a) => (scoreOf(a) ?? 0) >= 60);
  const growthWeak =
    (scoreOf(copper) !== null && scoreOf(copper) <= 40) ||
    (scoreOf(spy) !== null && scoreOf(spy) <= 40 && scoreOf(qqq) !== null && scoreOf(qqq) <= 40);
  const weakRefs = [copper, spy, qqq].filter((a) => scoreOf(a) !== null && scoreOf(a) <= 40);

  const cheapCore = assets.filter(
    (a) =>
      ['美股', 'A股', '港股', '日股', '商品'].includes(a.category) &&
      scoreOf(a) !== null &&
      scoreOf(a) <= 30
  );

  const reflationHit =
    !oilHot &&
    macroScore >= 50 &&
    scoreOf(copper) !== null &&
    scoreOf(copper) >= 65 &&
    scoreOf(spy) !== null &&
    scoreOf(spy) >= 60;

  const ratios = data.cross_ratios || {};
  const sb = ratios.stock_bond_corr || null;
  const bw = ratios.brent_wti || null;
  const cg = ratios.copper_gold || null;
  const gs = ratios.gold_silver || null;
  const go = ratios.gold_oil || null;
  const crack = ratios.crack_321 || null;
  const gscpi = ratios.gscpi || null;
  const gpr = ratios.gpr || null;
  const airbagFailed = sb?.regime === 'airbag_failed';

  const allRules = [
    {
      id: 'airbag_failed',
      tone: 'hot',
      color: TONE_COLORS.hot,
      tag: '安全气囊失效',
      title: '股票和国债同涨同跌，长债躲不了大跌',
      condition: '126日股债相关性 > +0.30 且持续 4 周',
      summary: '通胀或供给冲击下股债不再跷跷板，防御垫建议倾向短债/现金加少量黄金。',
      triggered: airbagFailed,
      evidence: sb
        ? [
            `126日股债相关 ${Number(sb.corr_126d ?? 0).toFixed(2)}`,
            sb.regime === 'airbag_ok'
              ? '安全气囊有效'
              : sb.regime === 'airbag_failed'
                ? `已失效 ${sb.sustained_days || 20} 交易日`
                : '对冲偏钝化'
          ]
        : ['等待股债相关性同步']
    },
    {
      id: 'stagflation',
      tone: 'hot',
      color: TONE_COLORS.hot,
      tag: '滞胀警报',
      title: '油价和利率一起往上冲',
      condition: '原油≥65分 且 10年美债期货≤40分',
      summary: '能源变贵、借钱也变贵，股市和普通消费承压，别轻易追高。',
      triggered: oilHot && bondWeak,
      evidence: [fmtAssetEvidence(oilRef), fmtAssetEvidence(bond)].filter(Boolean)
    },
    {
      id: 'energy_shock',
      tone: 'hot',
      color: TONE_COLORS.hot,
      tag: '能源异动',
      title: '能源价格冲得太猛了',
      condition: '原油或天然气≥75分，或高于均线20%+',
      summary: '原油或天然气远高于常年均价，可能推高物价并压缩降息空间。',
      triggered: energyExtreme.length > 0,
      evidence: [
        ...(energyExtreme.length > 0 ? energyExtreme : energyList.slice(0, 2)).map(
          fmtAssetEvidence
        ),
        ...(bw
          ? [`布伦特-WTI价差 $${Number(bw.spread ?? 0).toFixed(1)}${bw.geo_shock ? '（地缘断供溢价）' : ''}`]
          : []),
        ...(crack
          ? [`3-2-1裂解价差 $${Number(crack.spread ?? 0).toFixed(1)}${crack.inflation_alert ? '（成品油通胀警报）' : ''}`]
          : []),
        ...(gscpi?.supply_chain_alert ? [`全球供应链压力 +${Number(gscpi.value).toFixed(2)}σ`] : [])
      ]
    },
    {
      id: 'liquidity_divergence',
      tone: 'hot',
      color: TONE_COLORS.hot,
      tag: '高危背离',
      title: '钱在收紧，美股却还在高位',
      condition: '钱松紧<45分 且 标普或纳指≥70分',
      summary: '市场上的钱没变多，但美股已经偏贵，小心随时补跌。',
      triggered: macroScore < 45 && usHot.length > 0,
      evidence: [
        `宏观流动性 ${Math.round(macroScore)}分`,
        ...(usHot.length > 0 ? usHot : [spy, qqq].filter(Boolean)).map(fmtAssetEvidence)
      ]
    },
    {
      id: 'risk_off',
      tone: 'warm',
      color: TONE_COLORS.warm,
      tag: '避险升温',
      title: '大资金正在躲进避险资产',
      condition: '黄金或美债≥60分 且 铜或美股≤40分',
      summary: '黄金或美债走强，而铜和股市偏弱，说明市场在担心经济降温。',
      triggered: safeStrong.length > 0 && growthWeak,
      evidence: [
        ...[
          ...(safeStrong.length > 0 ? safeStrong.slice(0, 1) : [gold].filter(Boolean)),
          ...(weakRefs.length > 0 ? weakRefs.slice(0, 2) : [copper].filter(Boolean))
        ].map(fmtAssetEvidence),
        ...(gs ? [`金银比 ${Number(gs.ratio ?? 0).toFixed(1)}${gs.risk_off ? '（避险偏紧）' : ''}`] : []),
        ...(go?.deflation_shock ? ['金油比+油价双确认通缩休克'] : []),
        ...(gpr?.elevated ? [`地缘风险GPR ${Number(gpr.value).toFixed(0)}（高位预警）`] : [])
      ]
    },
    {
      id: 'tailwind_resonance',
      tone: 'cold',
      color: TONE_COLORS.cold,
      tag: '顺风窗口',
      title: '钱松又有便宜货，可以慢慢买',
      condition: '钱松紧≥60分 且 有核心资产≤30分',
      summary: '大环境水龙头开着，又有核心资产在低位，适合分批布局。',
      triggered: macroScore >= 60 && cheapCore.length > 0,
      evidence: [
        `宏观流动性 ${Math.round(macroScore)}分`,
        ...cheapCore.slice(0, 2).map(fmtAssetEvidence)
      ]
    },
    {
      id: 'reflation',
      tone: 'cool',
      color: TONE_COLORS.cool,
      tag: '经济转暖',
      title: '实体和股市一起转暖',
      condition: '无滞胀、钱≥50分、铜≥65分 且 标普≥60分',
      summary: '铜价和股市同步走强，说明全球制造业和赚钱预期都在回暖。',
      triggered: reflationHit,
      evidence: [
        ...[fmtAssetEvidence(copper), fmtAssetEvidence(spy)].filter(Boolean),
        ...(cg ? [`铜金比动量 ${Number(cg.tanh_z ?? 0) >= 0 ? '+' : ''}${Number(cg.tanh_z ?? 0).toFixed(2)}`] : [])
      ]
    }
  ];

  // If backend provided precomputed cross_signals, merge triggered status
  if (Array.isArray(data.cross_signals) && data.cross_signals.length > 0) {
    const backendById = Object.fromEntries(data.cross_signals.map((s) => [s.id, s]));
    for (const rule of allRules) {
      if (backendById[rule.id]) {
        rule.triggered = true;
        if (Array.isArray(backendById[rule.id].evidence)) {
          rule.evidence = backendById[rule.id].evidence;
        }
      }
    }
  }

  return {
    triggered: allRules.filter((r) => r.triggered),
    allRules
  };
}

export function evaluateCrossSignals(data) {
  return evaluateCrossSignalsFull(data).triggered;
}

function buildHeadline(score, hasHot, hasCheap, topHotResonance, fuses = []) {
  if (Array.isArray(fuses) && fuses.length > 0) {
    return '宏观警报拉响，先防守降仓';
  }
  if (topHotResonance) {
    if (topHotResonance.id === 'airbag_failed') return '股债同跌安全带失效，防波动';
    if (topHotResonance.id === 'stagflation') return '油价利率双冲，先防守别追高';
    if (topHotResonance.id === 'energy_shock') return '能源涨太猛，小心通胀反复';
    if (topHotResonance.id === 'liquidity_divergence') return '钱紧美股还高，防补跌';
  }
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
  const triggered = evaluateCrossSignals(data);
  const topHotResonance = triggered.find((s) => s.tone === 'hot') || null;
  const rawFuses = Array.isArray(data?.macro_pulse?.active_fuses)
    ? data.macro_pulse.active_fuses
    : [];
  const fuses = rawFuses.map(fuseAlertPlain).filter(Boolean);

  let price = toned('都正常', 'ok');
  if (hot.length && cheap.length) price = toned('有贵有便宜', 'warm');
  else if (hot.length) price = toned(`${hot.length}个太贵`, 'hot');
  else if (cheap.length) price = toned(`${cheap.length}个便宜`, 'cold');

  return {
    headline: buildHeadline(score, hot.length > 0, cheap.length > 0, topHotResonance, fuses),
    money: moneyTemp(score),
    price,
    hot,
    cheap,
    fuses,
    fusePenalty: Number(data?.macro_pulse?.fuse_penalty ?? 0)
  };
}

export function relativeTime(ts, fallback = '') {
  const seconds = Date.now() / 1000 - Number(ts);
  if (!ts || !Number.isFinite(seconds)) return fallback;
  if (seconds < 3600) return `${Math.max(1, Math.round(seconds / 60))}分钟前`;
  if (seconds < 86400) return `${Math.round(seconds / 3600)}小时前`;
  return `${Math.round(seconds / 86400)}天前`;
}
