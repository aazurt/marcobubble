import test from 'node:test';
import assert from 'node:assert/strict';
import { buildVerdict, buildWatchtowerSummary, fuseAlertPlain, indicatorPlain } from './plain.js';

test('indicatorPlain supports all v4 macro indicators', () => {
  for (const id of ['net_liquidity', 'repo_plumbing', 'g3_carry', 'nfci_core', 'dfii10', 'broad_usd', 'yield_curve']) {
    const res = indicatorPlain({ id, score: 72 });
    assert.ok(res.name && res.name.length > 0, `missing plain name for ${id}`);
    assert.equal(res.effect, '对市场有利');
  }
});

test('fuseAlertPlain formats active tail fuse into plain-language alert', () => {
  const res = fuseAlertPlain({
    id: 'repo_freeze',
    title: '美元现金管道卡顿',
    penalty: -10,
    plain_desc: '银行间隔夜拆借美元利率冲破常规水位',
    evidence: ['SOFR-IORB +32.0 bps']
  });
  assert.equal(res.id, 'repo_freeze');
  assert.equal(res.penalty, -10);
  assert.match(res.headline, /现金管道|卡顿/);
});

test('buildVerdict surfaces active fuses and upgrades headline when fuse trips', () => {
  const verdict = buildVerdict({
    macro_pulse: {
      score: 48,
      base_score: 58,
      fuse_penalty: -10,
      active_fuses: [
        {
          id: 'repo_freeze',
          title: '美元现金管道卡顿',
          penalty: -10,
          plain_desc: '银行间隔夜拆借美元利率冲破常规水位',
          evidence: ['SOFR-IORB +32.0 bps']
        }
      ]
    },
    world_bubble: []
  });
  assert.equal(verdict.fuses.length, 1);
  assert.match(verdict.headline, /熔断|警报|防守/);
});

import { evaluateCrossSignalsFull } from './plain.js';

test('evaluateCrossSignalsFull triggers airbag_failed when stock_bond_corr regime is airbag_failed', () => {
  const { triggered, allRules } = evaluateCrossSignalsFull({
    macro_pulse: { score: 55 },
    world_bubble: [],
    cross_ratios: {
      stock_bond_corr: {
        corr_63d: 0.42,
        corr_126d: 0.38,
        sustained_days: 24,
        regime: 'airbag_failed'
      },
      brent_wti: { spread: 8.5, change_20d: 3.6, geo_shock: true }
    }
  });
  assert.ok(allRules.some((r) => r.id === 'airbag_failed'));
  assert.ok(triggered.some((r) => r.id === 'airbag_failed'));
});

import { getMacroReportBoard } from './macroCalendar.js';

test('getMacroReportBoard includes Asia-Pacific tech/trade leading reports', () => {
  const board = getMacroReportBoard(null, null, new Date('2027-01-01T00:00:00Z'));
  const titles = [...board.upcoming, ...board.recent].map((e) => e.title);
  assert.ok(titles.some((t) => t.includes('韩国月度出口')), 'missing Korea exports');
  assert.ok(titles.some((t) => t.includes('SIA 全球月度半导体')), 'missing SIA chip sales');
});

test('buildWatchtowerSummary always lists all 4 fuses, cross ratios, and 10M SMA status', () => {
  const calm = buildWatchtowerSummary({
    macro_pulse: {
      score: 62,
      active_fuses: [],
      tail_telemetry: {
        hy_oas_bps: 310,
        vix_ratio: 0.88,
        sofr_iorb_bps: 2.5,
        usdjpy_5d_pct: -0.6
      }
    },
    cross_ratios: {
      stock_bond_corr: { corr_126d: -0.32, regime: 'airbag_ok' },
      brent_wti: { spread: 3.4, geo_shock: false },
      copper_gold: { tanh_z: 0.41, regime: 'expansion' },
      gold_silver: { ratio: 74.2, risk_off: false }
    },
    world_bubble: [
      { symbol: 'SPY', name: '标普500', category: '美股', sma10m: { below_buffer: false, monthly_close: 600, sma10m: 560 } }
    ]
  });
  assert.equal(calm.hasAlert, false);
  assert.equal(calm.fuses.length, 4);
  assert.ok(calm.fuses.every((f) => f.status === 'ok'));
  assert.ok(calm.ratios.length >= 4);
  assert.equal(calm.sma10m.belowCount, 0);
  assert.match(calm.headline, /均正常/);

  const tripped = buildWatchtowerSummary({
    macro_pulse: {
      score: 40,
      active_fuses: [{ id: 'repo_freeze', title: '美元现金管道卡顿', penalty: -10 }],
      tail_telemetry: { sofr_iorb_bps: 28.0 }
    },
    cross_ratios: {
      stock_bond_corr: { corr_126d: 0.41, regime: 'airbag_failed' }
    },
    world_bubble: []
  });
  assert.equal(tripped.hasAlert, true);
  assert.equal(tripped.fuses.find((f) => f.id === 'repo_freeze').status, 'alert');
});

test('getMacroReportBoard never lets bare wire headline shadow official snapshot facts/takeaway', () => {
  const now = new Date('2026-12-24T15:00:00Z'); // 23:00 BJT (within 7d of Dec 18 BOJ)
  const newsData = {
    items: [],
    headlines: [
      {
        title: 'BOJ holds policy rate steady at December meeting',
        title_zh: '日本央行12月会议维持利率不变',
        source: 'Reuters',
        ts: Math.floor(new Date('2026-12-18T04:00:00Z').getTime() / 1000)
      },
      {
        title: 'Taiwan MOEA export orders rise in November',
        title_zh: '台湾经济部11月外销订单增长',
        source: 'Reuters',
        ts: Math.floor(new Date('2026-12-21T09:00:00Z').getTime() / 1000)
      }
    ]
  };
  const snapshots = {
    boj_rate: {
      headline: '日本央行短端政策利率 0.50%（2026-12）',
      takeaway: '日本加息节奏直接影响日元汇率与全球套息交易资金流向。',
      detail: '最新日本短端政策利率参考值为 0.50%（前值 0.25%）。',
      facts: [
        { label: '最新利率', value: '0.50%' },
        { label: '前值', value: '0.25%' }
      ],
      source: 'FRED / OECD'
    },
    cn_lpr: {
      headline: '中国短端政策利率参考 1.50%（2026-12）',
      takeaway: '利率下行降低实体融资成本，利好 A股、港股与顺周期板块。',
      detail: '最新中国短端利率参考值为 1.50%（前值 1.50%）。',
      facts: [{ label: '最新利率', value: '1.50%' }],
      source: 'FRED / OECD'
    }
  };
  const board = getMacroReportBoard(newsData, snapshots, now);
  const boj = board.recent.find((r) => r.title.includes('日本央行'));
  assert.ok(boj && boj.digest, 'BOJ should appear in recent reports with digest');
  assert.equal(boj.digest.type, 'official', 'bare wire must not shadow official snapshot');
  assert.ok(boj.digest.facts.length > 0, 'BOJ must have core facts');
  assert.ok(boj.digest.takeaway.length > 0, 'BOJ must have core takeaway');

  const lpr = board.recent.find((r) => r.title.includes('LPR'));
  assert.ok(lpr && lpr.digest && lpr.digest.facts.length > 0, 'China LPR must attach official snapshot');

  const moea = board.recent.find((r) => r.title.includes('台湾经济部'));
  assert.ok(moea && moea.digest, 'MOEA should match wire headline');
  assert.ok(moea.digest.takeaway.length > 0, 'wire fallback must still populate non-empty takeaway from watch');
});

test('getMacroReportBoard uses archived report_digests and merges official facts when AI facts empty', () => {
  const now = new Date('2026-12-25T15:00:00Z');
  const newsData = {
    items: [],
    report_digests: [
      {
        title: 'US Core PCE cools in line with forecasts',
        title_zh: '美国核心PCE符合预期温和回落',
        takeaway: '通胀降温巩固降息预期，利好美债与科技股。',
        what: '核心PCE通胀继续向2%目标靠拢。',
        facts: [],
        source: 'Reuters',
        ts: Math.floor(new Date('2026-12-25T14:00:00Z').getTime() / 1000)
      }
    ],
    headlines: []
  };
  const snapshots = {
    us_pce: {
      headline: '美国核心 PCE 同比 2.60%（2026-11）',
      takeaway: '美联储最看重的通胀指标，向 2% 靠拢越利好宽松。',
      facts: [{ label: '最新同比', value: '2.60%' }],
      source: 'FRED'
    }
  };
  const board = getMacroReportBoard(newsData, snapshots, now);
  const pce = board.recent.find((r) => r.title.includes('核心 PCE'));
  assert.ok(pce && pce.digest, 'US PCE should appear in recent reports');
  assert.equal(pce.digest.type, 'ai');
  assert.match(pce.digest.takeaway, /通胀降温/);
  assert.equal(pce.digest.facts.length, 1, 'should backfill official facts when AI facts empty');
  assert.equal(pce.digest.facts[0].value, '2.60%');
});

test('getMacroReportBoard attaches targeted snapshots to Taiwan MOEA and APAC/China reports', () => {
  const now = new Date('2026-12-25T12:00:00Z');
  const snapshots = {
    tw_moea: {
      headline: 'Taiwan export orders rise 14.3% y/y to $58.4 billion in November',
      takeaway: '全球 AI 服务器与消费电子供应链最硬的订单晴雨表，超预期利好科技股与铜。',
      detail: 'Taiwan export orders rise 14.3% y/y to $58.4 billion in November（Reuters，2026-12-21）',
      facts: [
        { label: '变化幅度', value: '14.3%' },
        { label: '规模', value: '$58.4B' }
      ],
      source: 'Reuters'
    }
  };
  const board = getMacroReportBoard(null, snapshots, now);
  const moea = board.recent.find((r) => r.title.includes('台湾经济部'));
  assert.ok(moea && moea.digest, 'MOEA should resolve targeted snapshot even with no newsData');
  assert.equal(moea.digest.type, 'official');
  assert.ok(moea.digest.facts.length >= 1, 'MOEA must display extracted core facts');
  assert.ok(moea.digest.takeaway.includes('AI 服务器'), 'MOEA must display core takeaway');
});
