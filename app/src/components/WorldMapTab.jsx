import React, { useEffect, useMemo, useRef, useState } from 'react';
import * as echarts from 'echarts';
import { feature } from 'topojson-client';
import worldAtlas from 'world-atlas/countries-110m.json';

let mapRegistered = false;
function ensureWorldMapRegistered() {
  if (mapRegistered) return;
  const geoJson = feature(worldAtlas, worldAtlas.objects.countries);
  // Filter out Antarctica for a cleaner financial world map view
  geoJson.features = geoJson.features.filter(
    (f) => f?.properties?.name !== 'Antarctica'
  );
  echarts.registerMap('world', geoJson);
  mapRegistered = true;
}

function getScoreColor(score) {
  if (score >= 75) return '#ef4444';
  if (score <= 25) return '#10b981';
  return '#38bdf8';
}

function getBadgeClass(status) {
  if (status === '过热') return 'badge badge-red';
  if (status === '低估') return 'badge badge-green';
  return 'badge badge-blue';
}

export default function WorldMapTab({ summary, regions = [], worldBubble = [] }) {
  const mapRef = useRef(null);
  const chartRef = useRef(null);
  const [selectedRegionName, setSelectedRegionName] = useState(
    regions[0]?.region || '美国'
  );

  const selectedRegion = useMemo(
    () =>
      regions.find((r) => r.region === selectedRegionName) || regions[0] || null,
    [regions, selectedRegionName]
  );

  const globalAssets = useMemo(
    () => worldBubble.filter((a) => a.region === '全球'),
    [worldBubble]
  );

  useEffect(() => {
    const el = mapRef.current;
    if (!el) return;

    ensureWorldMapRegistered();
    if (!chartRef.current) {
      chartRef.current = echarts.init(el, null, { renderer: 'canvas' });
    }
    const chart = chartRef.current;

    const mapData = regions
      .filter((r) => r.map_name && r.map_name !== 'Hong Kong')
      .map((r) => ({
        name: r.map_name,
        value: r.score,
        regionName: r.region,
        status: r.status,
        itemStyle: {
          areaColor: getScoreColor(r.score) + '66',
          borderColor: getScoreColor(r.score),
          borderWidth: r.region === selectedRegionName ? 2 : 1
        }
      }));

    const pinData = regions.map((r) => ({
      name: r.region,
      value: [...r.coords, r.score],
      status: r.status,
      itemStyle: {
        color: getScoreColor(r.score),
        shadowBlur: 10,
        shadowColor: getScoreColor(r.score)
      }
    }));

    chart.setOption({
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'item',
        backgroundColor: '#131822',
        borderColor: '#2a354b',
        textStyle: { color: '#e6edf7', fontSize: 12 },
        formatter: (params) => {
          const rName = params?.data?.regionName || params?.name;
          const found = regions.find(
            (r) => r.region === rName || r.map_name === params?.name
          );
          if (!found) return '';
          return `<strong>${found.region}</strong><br/>泡沫温度：${found.score} 分（${found.status}）`;
        }
      },
      geo: {
        map: 'world',
        roam: false,
        zoom: 1.18,
        center: [22, 22],
        itemStyle: {
          areaColor: '#171e2c',
          borderColor: '#263147',
          borderWidth: 0.7
        },
        emphasis: {
          label: { show: false },
          itemStyle: { areaColor: '#25324a' }
        },
        regions: mapData.map((m) => ({
          name: m.name,
          itemStyle: m.itemStyle
        }))
      },
      series: [
        {
          name: '区域温度',
          type: 'effectScatter',
          coordinateSystem: 'geo',
          rippleEffect: { brushType: 'stroke', scale: 3.2 },
          symbolSize: (val) => (val[2] >= 75 || val[2] <= 25 ? 12 : 9),
          label: {
            show: true,
            position: 'top',
            distance: 5,
            color: '#e6edf7',
            fontSize: 10,
            fontWeight: 600,
            backgroundColor: 'rgba(11,14,20,0.72)',
            padding: [2, 5],
            borderRadius: 4,
            formatter: (p) => `${p.name} ${p.value[2]}`
          },
          data: pinData
        }
      ]
    });

    const onClick = (params) => {
      const target =
        regions.find(
          (r) => r.region === params?.name || r.map_name === params?.name
        ) || null;
      if (target) {
        setSelectedRegionName(target.region);
      }
    };

    chart.off('click');
    chart.on('click', onClick);

    const ro = new ResizeObserver(() => {
      if (chartRef.current) chartRef.current.resize();
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
    };
  }, [regions, selectedRegionName]);

  useEffect(() => {
    return () => {
      if (chartRef.current) {
        chartRef.current.dispose();
        chartRef.current = null;
      }
    };
  }, []);

  return (
    <div className="tab-content">
      {summary && (
        <section className="verdict-card">
          <div className="verdict-eyebrow">今日一句话结论</div>
          <div className="verdict-headline">{summary.headline}</div>
          <p className="verdict-sub">{summary.macro_plain}</p>
          <div className="verdict-hint">💡 应对参考：{summary.action_hint}</div>
        </section>
      )}

      <div className="fold-split-grid">
        <section className="data-card map-card">
          <div className="map-card-header">
            <div>
              <h3 className="card-title">全球市场泡沫热力图</h3>
              <div className="card-subtitle">点击地图圆点或下方地区切换结论</div>
            </div>
            <div className="map-legend">
              <span className="legend-item">
                <i style={{ background: '#10b981' }} /> 低估
              </span>
              <span className="legend-item">
                <i style={{ background: '#38bdf8' }} /> 正常
              </span>
              <span className="legend-item">
                <i style={{ background: '#ef4444' }} /> 过热
              </span>
            </div>
          </div>

          <div ref={mapRef} className="world-map-canvas" />

          <div className="region-pills">
            {regions.map((r) => {
              const active = r.region === selectedRegion?.region;
              return (
                <button
                  key={r.region}
                  type="button"
                  className={`region-pill ${active ? 'active' : ''}`}
                  onClick={() => setSelectedRegionName(r.region)}
                >
                  <span>{r.region}</span>
                  <strong style={{ color: getScoreColor(r.score) }}>
                    {r.score.toFixed(1)}
                  </strong>
                </button>
              );
            })}
          </div>
        </section>

        <div className="fold-right-col">
          {selectedRegion && (
            <section className="data-card region-detail-card">
              <div className="card-header">
                <div className="card-title-group">
                  <h3 className="card-title">{selectedRegion.region}市场结论</h3>
                  <span className={getBadgeClass(selectedRegion.status)}>
                    {selectedRegion.status}
                  </span>
                </div>
                <span
                  className="card-score-pill"
                  style={{ color: getScoreColor(selectedRegion.score) }}
                >
                  {selectedRegion.score.toFixed(1)}
                </span>
              </div>

              <p className="region-conclusion">{selectedRegion.conclusion}</p>

              <div className="region-asset-list">
                {selectedRegion.assets.map((a) => (
                  <div className="region-asset-row" key={a.symbol}>
                    <div>
                      <strong>{a.name}</strong>
                      <span className="symbol-tag" style={{ marginLeft: 6 }}>
                        {a.symbol}
                      </span>
                    </div>
                    <div className="region-asset-right">
                      <span className="muted-sm">现价 {a.price}</span>
                      <strong style={{ color: getScoreColor(a.bubble_score) }}>
                        {a.bubble_score.toFixed(1)}分
                      </strong>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          )}

          {globalAssets.length > 0 && (
            <section className="data-card">
              <div className="card-header" style={{ marginBottom: 8 }}>
                <h3 className="card-title">全球无国界资产（黄金 / 加密）</h3>
              </div>
              <div className="global-asset-list">
                {globalAssets.map((a) => (
                  <div className="global-asset-item" key={a.symbol}>
                    <div className="global-asset-top">
                      <div>
                        <strong>{a.name}</strong>
                        <span className="symbol-tag" style={{ marginLeft: 6 }}>
                          {a.symbol}
                        </span>
                      </div>
                      <div className="region-asset-right">
                        <span className={getBadgeClass(a.status)}>{a.status}</span>
                        <strong style={{ color: getScoreColor(a.bubble_score) }}>
                          {a.bubble_score.toFixed(1)}
                        </strong>
                      </div>
                    </div>
                    <div className="global-asset-verdict">{a.plain_verdict}</div>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
