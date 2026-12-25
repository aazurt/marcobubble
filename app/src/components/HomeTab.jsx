import React, { useState } from 'react';
import WorldMap from './WorldMap';
import TempBar from './TempBar';
import { assetTemp, buildVerdict, buildWatchtowerSummary, evaluateCrossSignalsFull } from '../utils/plain';
import { getMacroReportBoard } from '../utils/macroCalendar';
import {
  evaluateBoundedDca,
  evaluateCustomAlerts,
  evaluateDefenseCushion,
  evaluateMonthlyBrake,
  evaluatePortfolioHealth,
  evaluateRebalancePlan,
  loadPortfolio,
  loadPortfolioPlan
} from '../utils/portfolio';

export default function HomeTab({
  data,
  newsData,
  onNavigate,
  onOpenPortfolio,
  portfolioTick
}) {
  const [openSignalId, setOpenSignalId] = useState(null);
  const [fuseExpanded, setFuseExpanded] = useState(false);
  const [radarExpanded, setRadarExpanded] = useState(false);
  const [watchtowerExpanded, setWatchtowerExpanded] = useState(false);
  const [calendarExpanded, setCalendarExpanded] = useState(false);
  const [calendarTab, setCalendarTab] = useState('upcoming');

  const verdict = buildVerdict(data);
  const { triggered: crossSignals, allRules } = evaluateCrossSignalsFull(data);
  const watchtower = buildWatchtowerSummary(data);
  const { upcoming: upcomingReports, recent: recentReports } = getMacroReportBoard(
    newsData,
    data?.report_snapshots
  );
  const nextEvent = upcomingReports[0] || null;
  const latestPublishedWithDigest =
    recentReports.find((r) => r.digest) || recentReports[0] || null;

  const assets = data.world_bubble || [];
  const regions = data.regions || [];

  const alloc = portfolioTick >= 0 ? loadPortfolio() : {};
  const portfolioPlan = portfolioTick >= 0 ? loadPortfolioPlan() : {};
  const portfolioHealth = evaluatePortfolioHealth(alloc, assets, data?.macro_pulse?.score);
  const rebalancePlan = evaluateRebalancePlan(alloc, portfolioPlan.targetAlloc, {
    monthlyContribution: portfolioPlan.monthlyContribution,
    lastRebalanceDate: portfolioPlan.lastRebalanceDate
  });
  const defenseCushion = evaluateDefenseCushion(data?.cross_ratios?.stock_bond_corr);
  const coreAvgBubble = assets.length > 0
    ? assets.reduce((s, a) => s + Number(a.bubble_score ?? 50), 0) / assets.length
    : 50;
  const boundedDca = portfolioPlan.monthlyContribution > 0
    ? evaluateBoundedDca(coreAvgBubble, {
        monthlyContribution: portfolioPlan.monthlyContribution,
        bulletPoolPct: portfolioPlan.bulletPoolPct || 0
      })
    : null;
  const monthlyBrake = evaluateMonthlyBrake(assets, data?.macro_pulse?.score);
  const customHits = evaluateCustomAlerts(assets);

  return (
    <div className="tab-content">
      <section className="verdict-card">
        <div className="verdict-eyebrow">今日结论</div>
        <div className="verdict-headline">
          {verdict.headline.split('，').map((clause, idx, all) => (
            <span key={clause}>
              {clause}
              {idx < all.length - 1 && '，'}
            </span>
          ))}
        </div>
        <div className="verdict-tiles">
          <button
            type="button"
            className="verdict-tile"
            onClick={() => onNavigate('macro')}
          >
            <span className="verdict-tile-label">市场上的钱</span>
            <strong style={{ color: verdict.money.color }}>{verdict.money.word}</strong>
          </button>
          <button
            type="button"
            className="verdict-tile"
            onClick={() => onNavigate('bubble')}
          >
            <span className="verdict-tile-label">资产价格</span>
            <strong style={{ color: verdict.price.color }}>{verdict.price.word}</strong>
          </button>
        </div>
      </section>

      {verdict.fuses && verdict.fuses.length > 0 && (
        <section className="data-card fuse-alert-card">
          <button
            type="button"
            className="resonance-radar-bar"
            onClick={() => setFuseExpanded((v) => !v)}
            aria-expanded={fuseExpanded}
          >
            <span className="resonance-radar-left">
              <span className="fuse-penalty-pill">
                熔断 {verdict.fusePenalty || verdict.fuses[0].penalty} 分
              </span>
              <span className="fuse-alert-headline">{verdict.fuses[0].headline}</span>
            </span>
            <span className="resonance-radar-right">
              <span className="chevron">{fuseExpanded ? '▲' : '▼'}</span>
            </span>
          </button>
          {fuseExpanded && (
            <div className="fuse-detail-list">
              {verdict.fuses.map((f) => (
                <div key={f.id} className="fuse-detail-item">
                  <div className="fuse-detail-top">
                    <strong>{f.title}</strong>
                    <span className="fuse-penalty-pill">{f.penaltyLabel}</span>
                  </div>
                  {f.plainDesc && <p className="fuse-detail-desc">{f.plainDesc}</p>}
                  {f.evidence.length > 0 && (
                    <div className="resonance-evidence">
                      {f.evidence.map((ev, idx) => (
                        <span key={idx} className="resonance-pill">{ev}</span>
                      ))}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {(upcomingReports.length > 0 || recentReports.length > 0) && (
        <section
          className={`data-card calendar-card ${nextEvent?.isSoon ? 'calendar-soon' : ''}`}
        >
          <button
            type="button"
            className="resonance-radar-bar"
            onClick={() => setCalendarExpanded((v) => !v)}
            aria-expanded={calendarExpanded}
          >
            <span className="resonance-radar-left">
              <span className={`calendar-badge ${nextEvent?.isSoon ? 'soon' : ''}`}>
                {nextEvent ? nextEvent.countdown : '本周摘要'}
              </span>
              <span className="calendar-next-title">
                {nextEvent ? nextEvent.title : latestPublishedWithDigest?.title}
              </span>
            </span>
            <span className="resonance-radar-right">
              <span className="resonance-radar-status">
                预告 {upcomingReports.length} · 已出 {recentReports.length}
              </span>
              <span className="chevron">{calendarExpanded ? '▲' : '▼'}</span>
            </span>
          </button>

          {!calendarExpanded && nextEvent?.isSoon && (
            <p className="calendar-watch-inline">
              [{nextEvent.region}] {nextEvent.date.slice(5)} {nextEvent.time} · {nextEvent.watch}
            </p>
          )}

          {!calendarExpanded && latestPublishedWithDigest?.digest && (
            <div className="recent-digest-preview">
              <span className="digest-pill">本周已出</span>
              <span>
                <strong>{latestPublishedWithDigest.title}</strong>：
                {latestPublishedWithDigest.digest.takeaway ||
                  latestPublishedWithDigest.digest.title}
              </span>
            </div>
          )}

          {calendarExpanded && (
            <div className="calendar-expanded-wrap">
              <div className="calendar-subtabs">
                <button
                  type="button"
                  className={`calendar-subtab ${calendarTab === 'upcoming' ? 'active' : ''}`}
                  onClick={() => setCalendarTab('upcoming')}
                >
                  未来 2 周预告 ({upcomingReports.length})
                </button>
                <button
                  type="button"
                  className={`calendar-subtab ${calendarTab === 'recent' ? 'active' : ''}`}
                  onClick={() => setCalendarTab('recent')}
                >
                  近 1 周已发布摘要 ({recentReports.length})
                </button>
              </div>

              {calendarTab === 'upcoming' ? (
                upcomingReports.length > 0 ? (
                  <div className="calendar-list">
                    {upcomingReports.map((ev, i) => (
                      <div key={`${ev.date}-${ev.title}-${i}`} className="calendar-row">
                        <div className="calendar-row-top">
                          <span>
                            <span className="region-chip">{ev.region}</span>{' '}
                            <strong>{ev.title}</strong>
                          </span>
                          <span className="calendar-row-time">
                            {ev.date.slice(5)} {ev.time}（{ev.countdown}）
                          </span>
                        </div>
                        <div className="calendar-row-watch">{ev.watch}</div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="portfolio-empty">未来 2 周暂无排期重磅报告。</div>
                )
              ) : recentReports.length > 0 ? (
                <div className="calendar-list">
                  {recentReports.map((ev, i) => (
                    <div key={`${ev.date}-${ev.title}-${i}`} className="calendar-row">
                      <div className="calendar-row-top">
                        <span>
                          <span className="region-chip">{ev.region}</span>{' '}
                          <strong>{ev.title}</strong>
                        </span>
                        <span className="calendar-row-time">
                          {ev.date.slice(5)}（{ev.daysAgoLabel}）
                        </span>
                      </div>
                      {ev.digest ? (
                        <div className="report-digest-body">
                          {ev.digest.takeaway && (
                            <div className="report-digest-takeaway">
                              结论：{ev.digest.takeaway}
                            </div>
                          )}
                          {ev.digest.what && (
                            <div className="calendar-row-watch">{ev.digest.what}</div>
                          )}
                          {!ev.digest.takeaway && !ev.digest.what && ev.digest.title && (
                            <div className="calendar-row-watch">{ev.digest.title}</div>
                          )}
                          {Array.isArray(ev.digest.facts) && ev.digest.facts.length > 0 && (
                            <div className="resonance-evidence" style={{ marginTop: 4, paddingTop: 4 }}>
                              {ev.digest.facts.map((f, idx) => (
                                <span key={idx} className="resonance-pill">
                                  {f.label ? `${f.label} ` : ''}
                                  {f.value}
                                </span>
                              ))}
                            </div>
                          )}
                        </div>
                      ) : (
                        <div className="calendar-row-watch">
                          已过发布时间，等待权威快讯或官方统计同步摘要（{ev.watch}）
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="portfolio-empty">过去 7 天内暂无已发布的重磅报告。</div>
              )}
            </div>
          )}
        </section>
      )}

      <section className="data-card resonance-card">
        <button
          type="button"
          className="resonance-radar-bar"
          onClick={() => setRadarExpanded((v) => !v)}
          aria-expanded={radarExpanded}
        >
          <span className="resonance-radar-left">
            <span
              className={`radar-dot ${crossSignals.length > 0 ? 'active' : 'calm'}`}
            />
            <span className="card-title" style={{ margin: 0 }}>
              跨资产共振雷达
            </span>
          </span>
          <span className="resonance-radar-right">
            <span className="resonance-radar-status">
              {crossSignals.length > 0 ? `触发 ${crossSignals.length} 项` : `${allRules.length} 项均正常`}
            </span>
            <span className="chevron">{radarExpanded ? '▲' : '▼'}</span>
          </span>
        </button>

        {crossSignals.length > 0 && (
          <div className="resonance-list">
            {crossSignals.map((sig) => {
              const isOpen = openSignalId === sig.id;
              return (
                <div
                  key={sig.id}
                  className={`resonance-item tone-${sig.tone || 'warm'}`}
                >
                  <button
                    type="button"
                    className="resonance-head"
                    onClick={() => setOpenSignalId(isOpen ? null : sig.id)}
                    aria-expanded={isOpen}
                  >
                    <span className="resonance-head-main">
                      <span
                        className="resonance-tag"
                        style={{
                          color: sig.color,
                          borderColor: `${sig.color}55`,
                          background: `${sig.color}18`
                        }}
                      >
                        {sig.tag}
                      </span>
                      <strong className="resonance-title">{sig.title}</strong>
                    </span>
                    <span className="chevron">{isOpen ? '▲' : '▼'}</span>
                  </button>
                  <p className="resonance-summary">{sig.summary}</p>
                  {isOpen && Array.isArray(sig.evidence) && sig.evidence.length > 0 && (
                    <div className="resonance-evidence">
                      {sig.evidence.map((line, i) => (
                        <span key={i} className="resonance-pill">
                          {line}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {radarExpanded && (
          <div className="radar-rules-list">
            {allRules.map((rule) => (
              <div key={rule.id} className="radar-rule-row">
                <div className="radar-rule-top">
                  <span className="radar-rule-name">{rule.tag}</span>
                  <span
                    className="radar-rule-badge"
                    style={{
                      color: rule.triggered ? rule.color : '#94a3b8'
                    }}
                  >
                    {rule.triggered ? '已触发' : '未触发'}
                  </span>
                </div>
                <div className="radar-rule-cond">{rule.condition}</div>
                {Array.isArray(rule.evidence) && rule.evidence.length > 0 && (
                  <div className="resonance-evidence" style={{ marginTop: 6, paddingTop: 0 }}>
                    {rule.evidence.map((line, i) => (
                      <span key={i} className="resonance-pill">
                        {line}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="data-card watchtower-card">
        <button
          type="button"
          className="resonance-radar-bar"
          onClick={() => setWatchtowerExpanded((v) => !v)}
          aria-expanded={watchtowerExpanded}
        >
          <span className="resonance-radar-left">
            <span className={`radar-dot ${watchtower.hasAlert ? 'active' : 'calm'}`} />
            <span className="card-title" style={{ margin: 0 }}>
              安全岗哨总览
            </span>
          </span>
          <span className="resonance-radar-right">
            <span className="resonance-radar-status">{watchtower.headline}</span>
            <span className="chevron">{watchtowerExpanded ? '▲' : '▼'}</span>
          </span>
        </button>

        {watchtowerExpanded && (
          <div className="watchtower-body">
            <div className="watchtower-group-title">4 条尾部熔断保险丝</div>
            <div className="watchtower-grid">
              {watchtower.fuses.map((f) => (
                <div key={f.id} className={`watchtower-tile status-${f.status}`}>
                  <div className="watchtower-tile-top">
                    <span>{f.name}</span>
                    <strong>{f.word}</strong>
                  </div>
                  <div className="watchtower-tile-val">{f.reading}</div>
                </div>
              ))}
            </div>

            <div className="watchtower-group-title">跨资产与全球晴雨表</div>
            <div className="watchtower-grid">
              {watchtower.ratios.map((r) => (
                <div key={r.id} className={`watchtower-tile status-${r.status}`}>
                  <div className="watchtower-tile-top">
                    <span>{r.name}</span>
                    <strong>{r.word}</strong>
                  </div>
                  <div className="watchtower-tile-val">{r.reading}</div>
                </div>
              ))}
            </div>

            <div className="watchtower-group-title">月末 10 月生命线巡航</div>
            <div className={`watchtower-sma-row status-${watchtower.sma10m.status}`}>
              {watchtower.sma10m.summary}
            </div>
          </div>
        )}
      </section>

      <section className="data-card portfolio-card">
        <div className="portfolio-card-head">
          <h3 className="card-title" style={{ margin: 0 }}>
            我的仓位体检
          </h3>
          <button
            type="button"
            className="portfolio-edit-btn"
            onClick={onOpenPortfolio}
          >
            {portfolioHealth ? '调整仓位 / 提醒' : '去设置 →'}
          </button>
        </div>

        {portfolioHealth ? (
          <>
            <div className={`portfolio-verdict tone-${portfolioHealth.tone}`}>
              {portfolioHealth.headline}
            </div>
            <div className="portfolio-tip">{portfolioHealth.tip}</div>
            <div className="portfolio-chips">
              {portfolioHealth.breakdown.map((b) => (
                <span key={b.id} className="resonance-pill">
                  {b.label.split('（')[0]} {b.normPct}% · {b.status}
                </span>
              ))}
            </div>
            {rebalancePlan && (
              <div className="rebalance-box">
                <div className="rebalance-head">{rebalancePlan.headline}</div>
                {rebalancePlan.cashflowPlan.length > 0 && (
                  <div className="rebalance-cashflow">
                    本月新资金建议优先补：
                    {rebalancePlan.cashflowPlan
                      .map((c) => `${c.label} ${c.amount}（缺口 ${c.gapPct}%）`)
                      .join(' · ')}
                  </div>
                )}
                <div className="rebalance-disclaimer">{rebalancePlan.disclaimer}</div>
              </div>
            )}
            {boundedDca && (
              <div className="rebalance-box">
                <div className="rebalance-head">{boundedDca.headline}</div>
                <div className="rebalance-cashflow">
                  参考投入 {boundedDca.investAmount}
                  {boundedDca.toBulletPool > 0 ? ` · 存子弹池 ${boundedDca.toBulletPool}` : ''}
                  {boundedDca.fromBulletPool > 0 ? ` · 动用子弹 ${boundedDca.fromBulletPool}` : ''}
                </div>
              </div>
            )}
            {monthlyBrake && monthlyBrake.level !== 'green' && (
              <div className={`defense-cushion-box tone-${monthlyBrake.tone}`}>
                <strong>{monthlyBrake.label}：</strong>
                {monthlyBrake.headline}
              </div>
            )}
            {defenseCushion && (
              <div className={`defense-cushion-box tone-${defenseCushion.tone}`}>
                <strong>防御垫质地：</strong>
                {defenseCushion.headline}
              </div>
            )}
          </>
        ) : (
          <div className="portfolio-empty">
            仅保存在手机本地。填一下现金、美股、A股、黄金等大致比例，自动帮你做仓位体检，还能设个人涨跌提醒。
          </div>
        )}

        {customHits.length > 0 && (
          <div className="custom-hits-box">
            {customHits.map((h) => (
              <div key={h.id} className="custom-hit-line">
                {h.label}
              </div>
            ))}
          </div>
        )}
      </section>

      <div className="fold-split-grid">
        <section className="data-card">
          <h3 className="card-title">现在贵不贵</h3>
          <div className="temp-list">
            {assets.map((a) => {
              const temp = assetTemp(a.bubble_score);
              return (
                <div className="temp-row" key={a.symbol}>
                  <span className="temp-name">{a.name}</span>
                  <TempBar score={a.bubble_score} color={temp.color} />
                  <strong className="temp-word" style={{ color: temp.color }}>
                    {temp.word}
                  </strong>
                </div>
              );
            })}
          </div>
          <div className="temp-scale">
            <span>便宜</span>
            <span>正常</span>
            <span>太贵</span>
          </div>
        </section>

        {regions.length > 0 && (
          <section className="data-card">
            <h3 className="card-title">全球地图</h3>
            <WorldMap regions={regions} />
          </section>
        )}
      </div>
    </div>
  );
}
