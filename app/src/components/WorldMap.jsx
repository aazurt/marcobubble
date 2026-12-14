import React, { useEffect, useRef } from 'react';
import * as echarts from 'echarts';
import { feature } from 'topojson-client';
import worldAtlas from 'world-atlas/countries-110m.json';
import { assetTemp } from '../utils/plain';

// East Asia pins sit close together: fan their labels out so they never overlap
const LABEL_POSITIONS = { China: 'left', Japan: 'top', 'Hong Kong': 'bottom' };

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

export default function WorldMap({ regions = [] }) {
  const mapRef = useRef(null);
  const chartRef = useRef(null);

  useEffect(() => {
    const el = mapRef.current;
    if (!el) return;

    ensureWorldMapRegistered();
    if (!chartRef.current) {
      chartRef.current = echarts.init(el, null, { renderer: 'canvas' });
    }
    const chart = chartRef.current;

    const pins = regions.map((r) => ({ ...r, temp: assetTemp(r.score) }));

    chart.setOption({
      backgroundColor: 'transparent',
      geo: {
        map: 'world',
        roam: false,
        silent: true,
        zoom: 1.18,
        center: [22, 22],
        itemStyle: {
          areaColor: '#171e2c',
          borderColor: '#263147',
          borderWidth: 0.7
        },
        regions: pins
          .filter((r) => r.map_name && r.map_name !== 'Hong Kong')
          .map((r) => ({
            name: r.map_name,
            itemStyle: {
              areaColor: r.temp.color + '66',
              borderColor: r.temp.color,
              borderWidth: 1
            }
          }))
      },
      series: [
        {
          type: 'effectScatter',
          coordinateSystem: 'geo',
          silent: true,
          rippleEffect: { brushType: 'stroke', scale: 3.2 },
          symbolSize: 10,
          label: {
            show: true,
            position: 'top',
            distance: 5,
            color: '#e6edf7',
            fontSize: 12,
            fontWeight: 700,
            backgroundColor: 'rgba(11,14,20,0.78)',
            padding: [3, 6],
            borderRadius: 4,
            formatter: (p) => `${p.name} ${p.data.word}`
          },
          data: pins.map((r) => ({
            name: r.region,
            value: [...r.coords, r.score],
            word: r.temp.word,
            label: { position: LABEL_POSITIONS[r.map_name] || 'top' },
            itemStyle: {
              color: r.temp.color,
              shadowBlur: 10,
              shadowColor: r.temp.color
            }
          }))
        }
      ]
    });

    const ro = new ResizeObserver(() => {
      if (chartRef.current) chartRef.current.resize();
    });
    ro.observe(el);

    return () => {
      ro.disconnect();
    };
  }, [regions]);

  useEffect(() => {
    return () => {
      if (chartRef.current) {
        chartRef.current.dispose();
        chartRef.current = null;
      }
    };
  }, []);

  return <div ref={mapRef} className="world-map-canvas" />;
}
