import test from 'node:test';
import assert from 'node:assert/strict';
import { buildVerdict, fuseAlertPlain, indicatorPlain } from './plain.js';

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
