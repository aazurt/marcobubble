import React, { useState } from 'react';
import WorldMap from './WorldMap';
import TempBar from './TempBar';
import { assetTemp, buildVerdict, evaluateCrossSignalsFull } from '../utils/plain';
import { getUpcomingMacroEvents } from '../utils/macroCalendar';
import {
  evaluateCustomAlerts,
  evaluatePortfolioHealth,
  loadPortfolio
} from '../utils/portfolio';

export default function HomeTab({ data, onNavigate, onOpenPortfolio, portfolioTick }) {
  const [openSignalId, setOpenSignalId] = useState(null);
  const [radarExpanded, setRadarExpanded] = useState(false);
  const [calendarExpanded, setCalendarExpanded] = useState(false);

  const verdict = buildVerdict(data);
  const { triggered: crossSignals, allRules } = evaluateCrossSignalsFull(data);
  const upcomingEvents = getUpcomingMacroEvents(data?.upcoming_events, 5);
  const nextEvent = upcomingEvents[0] || null;
  const assets = data.world_bubble || [];
  const regions = data.regions || [];

  // Re-read local portfolio when portfolioTick changes
  const alloc = portfolioTick >= 0 ? loadPortfolio() : {};
  const portfolioHealth = evaluatePortfolioHealth(alloc, assets, data?.macro_pulse?.score);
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

      {nextEvent && (
        <section className={`data-card calendar-card ${nextEvent.isSoon ? 'calendar-soon' : ''}`}>
          <button
            type="button"
            className="resonance-radar-bar"
            onClick={() => setCalendarExpanded((v) => !v)}
            aria-expanded={calendarExpanded}
          >
            <span className="resonance-radar-left">
              <span className={`calendar-badge ${nextEvent.isSoon ? 'soon' : ''}`}>
                {nextEvent.countdown}
              </span>
              <span className="calendar-next-title">{nextEvent.title}</span>
            </span>
            <span className="resonance-radar-right">
              <span className="resonance-radar-status">
                {nextEvent.date.slice(5)} {nextEvent.time}
              </span>
              <span className="chevron">{calendarExpanded ? '▲' : '▼'}</span>
            </span>
          </button>

          {nextEvent.isSoon && !calendarExpanded && (
            <p className="calendar-watch-inline">{nextEvent.watch}</p>
          )}

          {calendarExpanded && (
            <div className="calendar-list">
              {upcomingEvents.map((ev, i) => (
                <div key={`${ev.date}-${ev.title}-${i}`} className="calendar-row">
                  <div className="calendar-row-top">
                    <strong>{ev.title}</strong>
                    <span className="calendar-row-time">
                      {ev.date} {ev.time}（{ev.countdown}）
                    </span>
                  </div>
                  <div className="calendar-row-watch">{ev.watch}</div>
                </div>
              ))}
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
              {crossSignals.length > 0 ? `触发 ${crossSignals.length} 项` : '6 项均正常'}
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
              </div>
            ))}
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
