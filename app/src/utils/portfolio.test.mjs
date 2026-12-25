import test from 'node:test';
import assert from 'node:assert/strict';
import { evaluateBoundedDca, evaluateDefenseCushion, evaluateMonthlyBrake, evaluateRebalancePlan } from './portfolio.js';

test('evaluateRebalancePlan detects 5/25 band drift and allocates monthly cashflow to underweight first', () => {
  // Major bucket us: target 50%, current 58% (+8pp >= 5pp -> overweight)
  // Minor bucket gold: target 10%, current 7% (-30% relative >= 25% -> underweight)
  // Major bucket cash: target 40%, current 35% (-5pp >= 5pp -> underweight)
  const plan = evaluateRebalancePlan(
    { us: 58, gold: 7, cash: 35 },
    { us: 50, gold: 10, cash: 40 },
    {
      monthlyContribution: 5000,
      lastRebalanceDate: '2026-01-01',
      now: new Date('2026-12-25')
    }
  );
  assert.equal(plan.needsRebalance, true);
  assert.equal(plan.inCooldown, false);
  const us = plan.items.find((i) => i.id === 'us');
  const gold = plan.items.find((i) => i.id === 'gold');
  assert.equal(us.triggered, true);
  assert.equal(us.direction, 'overweight');
  assert.equal(gold.triggered, true);
  assert.equal(gold.direction, 'underweight');
  assert.ok(plan.cashflowPlan.length > 0);
  const totalAllocated = plan.cashflowPlan.reduce((s, x) => s + x.amount, 0);
  assert.equal(totalAllocated, 5000);
});

test('evaluateRebalancePlan respects 90-day cooldown after last rebalance', () => {
  const plan = evaluateRebalancePlan(
    { us: 60, cash: 40 },
    { us: 50, cash: 50 },
    {
      monthlyContribution: 3000,
      lastRebalanceDate: '2026-11-15',
      now: new Date('2026-12-25')
    }
  );
  assert.equal(plan.inCooldown, true);
  assert.ok(plan.cooldownDaysLeft > 0);
  assert.match(plan.headline, /冷静期/);
});

test('evaluateDefenseCushion switches guidance when stock-bond airbag fails', () => {
  const infl = evaluateDefenseCushion({ corr_126d: 0.42, regime: 'airbag_failed' });
  assert.equal(infl.mode, 'inflation_defense');
  assert.equal(infl.tone, 'hot');
  assert.match(infl.headline, /短债|黄金/);

  const defl = evaluateDefenseCushion({ corr_126d: -0.35, regime: 'airbag_ok' });
  assert.equal(defl.mode, 'deflation_defense');
  assert.equal(defl.tone, 'cold');
});

test('evaluateBoundedDca maps bubble score to 0.7x-1.4x and enforces bullet pool hard cap', () => {
  const cheap = evaluateBoundedDca(20, { monthlyContribution: 10000, bulletPoolPct: 5 });
  assert.equal(cheap.multiplier, 1.4);
  assert.equal(cheap.investAmount, 14000);

  const hot = evaluateBoundedDca(90, { monthlyContribution: 10000, bulletPoolPct: 10 });
  assert.equal(hot.multiplier, 0.7);
  assert.equal(hot.investAmount, 7000);
  assert.equal(hot.toBulletPool, 3000);

  // Bullet pool at 20% hard cap -> forced back to 1.0x even when bubble score is 90
  const capped = evaluateBoundedDca(90, { monthlyContribution: 10000, bulletPoolPct: 20 });
  assert.equal(capped.multiplier, 1.0);
  assert.equal(capped.cappedAtLimit, true);
});

test('evaluateMonthlyBrake classifies yellow, orange, and red risk levels', () => {
  const yellow = evaluateMonthlyBrake(
    [{ symbol: 'SPY', name: '标普500', bubble_score: 84, sma10m: { below_buffer: false } }],
    55
  );
  assert.equal(yellow.level, 'yellow');

  const orange = evaluateMonthlyBrake(
    [{ symbol: 'SPY', name: '标普500', bubble_score: 78, sma10m: { below_buffer: true } }],
    50
  );
  assert.equal(orange.level, 'orange');

  const red = evaluateMonthlyBrake(
    [{ symbol: 'SPY', name: '标普500', bubble_score: 60, sma10m: { below_buffer: true } }],
    30
  );
  assert.equal(red.level, 'red');
});
