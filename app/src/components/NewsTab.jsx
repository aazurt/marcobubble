import React, { useState } from 'react';
import { relativeTime } from '../utils/plain';

function getImpactMeta(item) {
  const asset = Array.isArray(item.affected_assets) ? item.affected_assets[0] : '';
  if (item.impact === '偏利好') {
    return { tone: 'bullish', label: asset ? `利好 ${asset}` : '利好' };
  }
  if (item.impact === '偏利空') {
    return { tone: 'bearish', label: asset ? `利空 ${asset}` : '利空' };
  }
  return { tone: 'neutral', label: '影响不大' };
}

function NewsCard({ item }) {
  const [open, setOpen] = useState(false);
  const impact = getImpactMeta(item);
  const facts = Array.isArray(item.facts) ? item.facts : [];
  const logic = Array.isArray(item.logic) ? item.logic : [];
  const what = item.what || item.summary_zh;
  const hasDetail = Boolean(what || logic.length || item.ai_verdict || item.url);

  return (
    <article className={`news-card impact-${impact.tone}`}>
      <div className="news-top">
        <span className={`impact-chip impact-${impact.tone}`}>{impact.label}</span>
        {item.is_breaking && <span className="breaking-chip">突发</span>}
        <span className="news-time">{relativeTime(item.ts, item.published_at)}</span>
      </div>

      <h3 className="news-title">{item.title_zh || item.title}</h3>

      {item.takeaway && <p className="news-takeaway">{item.takeaway}</p>}

      {facts.length > 0 && (
        <div className="fact-grid">
          {facts.map((fact, idx) => (
            <div className="fact-cell" key={`${fact.label}-${idx}`}>
              <strong>{fact.value}</strong>
              <span>{fact.label}</span>
            </div>
          ))}
        </div>
      )}

      {hasDetail && (
        <button
          type="button"
          className="news-toggle"
          onClick={() => setOpen((v) => !v)}
          aria-expanded={open}
        >
          {open ? '收起 ▲' : '为什么？ ▼'}
        </button>
      )}

      {open && (
        <div className="detail-box">
          {what && <p>{what}</p>}
          {logic.length > 0 ? (
            <ol className="logic-chain">
              {logic.map((step, idx) => (
                <li key={idx}>{step}</li>
              ))}
            </ol>
          ) : (
            item.ai_verdict && <p>{item.ai_verdict}</p>
          )}
          <div className="news-foot">
            <span>{item.source}</span>
            {item.url && (
              <a href={item.url} target="_blank" rel="noopener noreferrer">
                看原文 ↗
              </a>
            )}
          </div>
        </div>
      )}
    </article>
  );
}

function WireRow({ row }) {
  return (
    <a
      className="wire-row"
      href={row.url}
      target="_blank"
      rel="noopener noreferrer"
    >
      <span className="wire-time">{relativeTime(row.ts, row.published_at)}</span>
      <span className="wire-title">{row.title_zh || row.title}</span>
      <span className="wire-source">{row.source}</span>
    </a>
  );
}

export default function NewsTab({ newsData }) {
  const items = newsData?.items || [];
  const wire = newsData?.headlines || [];
  const sorted = [...items].sort((a, b) => (Number(b.ts) || 0) - (Number(a.ts) || 0));
  const sortedWire = [...wire].sort((a, b) => (Number(b.ts) || 0) - (Number(a.ts) || 0));

  if (sorted.length === 0 && sortedWire.length === 0) {
    return <div className="empty-state">暂时没有大事</div>;
  }

  return (
    <div className="tab-content">
      <div className="responsive-card-grid">
        {sorted.map((item, idx) => (
          <NewsCard key={item.key || `${item.url}-${idx}`} item={item} />
        ))}
      </div>
      {sortedWire.length > 0 && (
        <section className="wire-section">
          <h3 className="wire-heading">更多快讯</h3>
          <div className="wire-list">
            {sortedWire.map((row, idx) => (
              <WireRow key={row.key || `${row.url}-${idx}`} row={row} />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
