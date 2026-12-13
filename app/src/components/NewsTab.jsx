import React, { useMemo, useState } from 'react';

const FILTERS = ['全部', '突发', '宏观', '美股', 'A股港股', '日股', '黄金', '加密'];

function getImpactMeta(impact) {
  if (impact === '偏利好') {
    return { badgeClass: 'badge-green', cardClass: 'impact-bullish', label: '偏利好' };
  }
  if (impact === '偏利空') {
    return { badgeClass: 'badge-red', cardClass: 'impact-bearish', label: '偏利空' };
  }
  return { badgeClass: 'badge-blue', cardClass: 'impact-neutral', label: impact || '中性' };
}

function normalizeTag(tag) {
  if (tag === 'A股/港股') return 'A股港股';
  return tag || '宏观';
}

export default function NewsTab({ newsData }) {
  const [filter, setFilter] = useState('全部');

  const items = newsData?.items || [];
  const filtered = useMemo(() => {
    if (filter === '全部') return items;
    if (filter === '突发') return items.filter((i) => i.is_breaking);
    return items.filter((i) => normalizeTag(i.tag) === filter);
  }, [items, filter]);

  const aiEnabled = newsData?.ai_enabled !== false;

  return (
    <div className="tab-content">
      <div className="news-header-bar">
        <span className="section-note">
          {aiEnabled
            ? '英文一手宏观源 · AI 筛噪深度解读'
            : '英文一手宏观源 · 原始快讯模式（未启用 AI 解读）'}
          {' · 更新：'}
          {newsData?.updated_at || '--'}
        </span>
      </div>

      <div className="filter-pills">
        {FILTERS.map((f) => (
          <button
            key={f}
            type="button"
            className={`filter-pill ${filter === f ? 'active' : ''}`}
            onClick={() => setFilter(f)}
          >
            {f}
          </button>
        ))}
      </div>

      {filtered.length === 0 ? (
        <div className="empty-state">当前分类下暂无核心宏观情报</div>
      ) : (
        <div className="responsive-card-grid">
          {filtered.map((item, idx) => {
            const impactMeta = getImpactMeta(item.impact);
            const displayTitle = item.title_zh || item.title || '';
            const displayTag = normalizeTag(item.tag);
            const assets = Array.isArray(item.affected_assets) ? item.affected_assets : [];

            return (
              <article
                key={`${item.url || displayTitle}-${idx}`}
                className={`news-card intel-card ${impactMeta.cardClass} ${
                  item.is_breaking ? 'is-breaking' : ''
                }`}
              >
                <div className="news-meta-row">
                  <div className="news-tags">
                    {item.is_breaking && (
                      <span className="badge badge-red breaking-badge">突发</span>
                    )}
                    <span className={`badge ${impactMeta.badgeClass}`}>
                      {impactMeta.label}
                    </span>
                    <span className="cat-tag">{displayTag}</span>
                    {item.source && <span className="news-source">{item.source}</span>}
                  </div>
                  <span className="news-time">{item.published_at || '--'}</span>
                </div>

                <h3 className="news-title">{displayTitle}</h3>

                {item.summary_zh && (
                  <p className="intel-summary">{item.summary_zh}</p>
                )}

                {item.ai_verdict && (
                  <div className={`intel-verdict ${impactMeta.cardClass}`}>
                    <div className="intel-verdict-label">✦ AI 核心判断</div>
                    <div className="intel-verdict-text">{item.ai_verdict}</div>
                  </div>
                )}

                <div className="intel-footer">
                  <div className="intel-assets">
                    {assets.map((asset, aIdx) => (
                      <span key={`${asset}-${aIdx}`} className="asset-capsule">
                        {asset}
                      </span>
                    ))}
                  </div>

                  {item.url && (
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="source-origin-link"
                    >
                      查看英文原文 ↗
                    </a>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}
