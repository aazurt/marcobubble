import React, { useMemo, useState } from 'react';

const FILTERS = ['全部', '突发', '宏观', '美股', 'A股/港股', '黄金', '加密'];

export default function NewsTab({ newsData }) {
  const [filter, setFilter] = useState('全部');

  const items = newsData?.items || [];
  const filtered = useMemo(() => {
    if (filter === '全部') return items;
    if (filter === '突发') return items.filter((i) => i.is_breaking);
    return items.filter((i) => i.tag === filter);
  }, [items, filter]);

  return (
    <div className="tab-content">
      <div className="news-header-bar">
        <span className="section-note">
          每小时自动抓取财经快讯 · 更新：{newsData?.updated_at || '--'}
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
        <div className="empty-state">当前分类下暂无最新快讯</div>
      ) : (
        <div className="responsive-card-grid">
          {filtered.map((item, idx) => (
            <a
              key={`${item.url}-${idx}`}
              href={item.url}
              target="_blank"
              rel="noopener noreferrer"
              className="news-card"
            >
              <div className="news-meta-row">
                <div className="news-tags">
                  {item.is_breaking && (
                    <span className="badge badge-red">突发</span>
                  )}
                  <span className="cat-tag">{item.tag}</span>
                  <span className="news-source">{item.source}</span>
                </div>
                <span className="news-time">{item.published_at}</span>
              </div>
              <div className="news-title">{item.title}</div>
            </a>
          ))}
        </div>
      )}
    </div>
  );
}
