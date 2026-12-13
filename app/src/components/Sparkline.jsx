import React, { useEffect, useRef } from 'react';
import * as echarts from 'echarts';

export default function Sparkline({
  data = [],
  color = '#38bdf8',
  height = 46
}) {
  const containerRef = useRef(null);
  const chartRef = useRef(null);

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    if (!chartRef.current) {
      chartRef.current = echarts.init(el, null, { renderer: 'canvas' });
    }

    const chart = chartRef.current;
    const validData = Array.isArray(data)
      ? data.filter((v) => typeof v === 'number' && Number.isFinite(v))
      : [];

    if (validData.length === 0) {
      chart.clear();
      return;
    }

    const minVal = Math.min(...validData);
    const maxVal = Math.max(...validData);
    const pad = maxVal === minVal ? Math.abs(maxVal || 1) * 0.05 : (maxVal - minVal) * 0.12;

    chart.setOption({
      animation: false,
      grid: { left: 2, right: 2, top: 4, bottom: 4 },
      xAxis: {
        type: 'category',
        show: false,
        boundaryGap: false,
        data: validData.map((_, i) => i)
      },
      yAxis: {
        type: 'value',
        show: false,
        min: minVal - pad,
        max: maxVal + pad
      },
      series: [
        {
          type: 'line',
          data: validData,
          smooth: 0.3,
          showSymbol: false,
          lineStyle: {
            color,
            width: 1.8
          },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: `${color}44` },
              { offset: 1, color: `${color}00` }
            ])
          }
        }
      ]
    });

    const handleResize = () => chart.resize();
    window.addEventListener('resize', handleResize);
    return () => {
      window.removeEventListener('resize', handleResize);
    };
  }, [data, color]);

  useEffect(() => {
    return () => {
      if (chartRef.current) {
        chartRef.current.dispose();
        chartRef.current = null;
      }
    };
  }, []);

  return (
    <div
      ref={containerRef}
      style={{ width: '100%', height: `${height}px` }}
      aria-label="sparkline"
    />
  );
}
