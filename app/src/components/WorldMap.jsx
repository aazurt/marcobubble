import React, { useEffect, useRef, useState } from 'react';
import { geoOrthographic, geoPath, geoGraticule10, geoDistance } from 'd3-geo';
import { feature } from 'topojson-client';
import worldAtlas from 'world-atlas/countries-110m.json';
import { assetTemp } from '../utils/plain';

// Antarctica is clipped at -84.7 in this dataset (the pole cap is missing),
// which looks broken on a sphere — the ocean fill already covers the pole.
const LAND = (() => {
  const gj = feature(worldAtlas, worldAtlas.objects.countries);
  gj.features = gj.features.filter((f) => f?.properties?.name !== 'Antarctica');
  return gj;
})();

const GRATICULE = geoGraticule10();

// East Asia pins sit close together: fan their labels out so they never overlap
const LABEL_OFFSETS = {
  China: [-14, -24],
  Japan: [16, -20],
  'Hong Kong': [18, 18],
  'United States of America': [0, -24]
};
const DEFAULT_OFFSET = [0, -24];

const AUTO_ROTATE_DEG_PER_SEC = 2.5;
const IDLE_RESUME_MS = 2600;
const INERTIA_HALF_LIFE_MS = 320;
const TAP_SLOP_PX = 8;

function clampLat(v) {
  return Math.max(-85, Math.min(85, v));
}

function roundRectPath(ctx, x, y, w, h, r) {
  const rr = Math.min(r, w / 2, h / 2);
  ctx.moveTo(x + rr, y);
  ctx.arcTo(x + w, y, x + w, y + h, rr);
  ctx.arcTo(x + w, y + h, x, y + h, rr);
  ctx.arcTo(x, y + h, x, y, rr);
  ctx.arcTo(x, y, x + w, y, rr);
  ctx.closePath();
}

export default function WorldMap({ regions = [] }) {
  const wrapRef = useRef(null);
  const canvasRef = useRef(null);
  const [selectedName, setSelectedName] = useState(null);
  const [hintVisible, setHintVisible] = useState(true);

  const pinsRef = useRef([]);
  const stateRef = useRef({
    rotation: [-108, -22],
    velocity: [0, 0],
    dragging: false,
    lastInteract: -Infinity,
    pinScreen: [],
    size: [0, 0],
    dpr: 1
  });

  pinsRef.current = regions.map((r) => ({ ...r, temp: assetTemp(r.score) }));

  useEffect(() => {
    const wrap = wrapRef.current;
    const canvas = canvasRef.current;
    if (!wrap || !canvas) return;
    const ctx = canvas.getContext('2d');
    const st = stateRef.current;
    if (import.meta.env.DEV) {
      window.__macrobubbleGlobe = st;
    }

    const resize = () => {
      const rect = wrap.getBoundingClientRect();
      const dpr = Math.min(window.devicePixelRatio || 1, 2.5);
      st.size = [rect.width, rect.height];
      st.dpr = dpr;
      canvas.width = Math.max(1, Math.round(rect.width * dpr));
      canvas.height = Math.max(1, Math.round(rect.height * dpr));
    };
    const ro = new ResizeObserver(resize);
    ro.observe(wrap);
    resize();

    const draw = (now) => {
      const [w, h] = st.size;
      if (w < 10 || h < 10) return;
      const rot = st.rotation;
      const radius = Math.max(40, Math.min(w, h) / 2 - 14);

      ctx.setTransform(st.dpr, 0, 0, st.dpr, 0, 0);
      ctx.clearRect(0, 0, w, h);

      const projection = geoOrthographic()
        .translate([w / 2, h / 2])
        .scale(radius)
        .rotate(rot)
        .clipAngle(90);
      const path = geoPath(projection, ctx);
      const viewCenter = [-rot[0], -rot[1]];

      // Ocean sphere with a soft light from the upper left
      const grad = ctx.createRadialGradient(
        w / 2 - radius * 0.4,
        h / 2 - radius * 0.45,
        radius * 0.15,
        w / 2,
        h / 2,
        radius * 1.08
      );
      grad.addColorStop(0, '#1b2942');
      grad.addColorStop(0.75, '#111a2c');
      grad.addColorStop(1, '#0a101d');
      ctx.beginPath();
      path({ type: 'Sphere' });
      ctx.fillStyle = grad;
      ctx.fill();

      // Graticule, barely visible, just enough to read as a globe
      ctx.beginPath();
      path(GRATICULE);
      ctx.strokeStyle = 'rgba(125, 155, 200, 0.07)';
      ctx.lineWidth = 0.5;
      ctx.stroke();

      // Land masses; regions with data get their temperature color
      const colorByName = {};
      for (const pin of pinsRef.current) {
        if (pin.map_name && pin.map_name !== 'Hong Kong') {
          colorByName[pin.map_name] = pin.temp.color;
        }
      }
      for (const f of LAND.features) {
        const hot = colorByName[f?.properties?.name];
        ctx.beginPath();
        path(f);
        ctx.fillStyle = hot ? hot + '55' : '#182031';
        ctx.fill();
        ctx.strokeStyle = hot ? hot + 'aa' : '#2a364e';
        ctx.lineWidth = hot ? 0.9 : 0.55;
        ctx.stroke();
      }

      // Rim light so the sphere edge reads as atmosphere
      ctx.beginPath();
      path({ type: 'Sphere' });
      ctx.strokeStyle = 'rgba(140, 180, 235, 0.35)';
      ctx.lineWidth = 1.1;
      ctx.stroke();

      // Region pins with a slow ripple, hidden on the far side
      const t = now / 1000;
      st.pinScreen = [];
      for (const pin of pinsRef.current) {
        const [lon, lat] = pin.coords || [];
        if (!Number.isFinite(lon) || !Number.isFinite(lat)) continue;
        const dist = geoDistance([lon, lat], viewCenter);
        if (dist > Math.PI / 2 - 0.06) continue;

        const pt = projection([lon, lat]);
        if (!pt) continue;
        const [x, y] = pt;
        const limb = Math.min(1, (Math.PI / 2 - dist) / 0.45);
        const alpha = 0.25 + 0.75 * limb;
        const color = pin.temp.color;

        for (let k = 0; k < 2; k += 1) {
          const phase = ((t * 0.55 + k * 0.5) % 1 + 1) % 1;
          const rr = 5 + phase * 13;
          ctx.beginPath();
          ctx.arc(x, y, rr, 0, Math.PI * 2);
          ctx.strokeStyle = color + Math.round((1 - phase) * 130 * alpha).toString(16).padStart(2, '0');
          ctx.lineWidth = 1.4;
          ctx.stroke();
        }

        ctx.beginPath();
        ctx.arc(x, y, 4.6, 0, Math.PI * 2);
        ctx.fillStyle = color;
        ctx.globalAlpha = alpha;
        ctx.fill();
        ctx.globalAlpha = 1;

        const label = `${pin.region} ${pin.temp.word}`;
        ctx.font = '700 12px system-ui, sans-serif';
        const tw = ctx.measureText(label).width;
        const [ox, oy] = LABEL_OFFSETS[pin.map_name] || DEFAULT_OFFSET;
        let lx = x + ox - tw / 2;
        let ly = y + oy - 10;
        lx = Math.max(4, Math.min(w - tw - 16, lx));
        ly = Math.max(4, Math.min(h - 24, ly));

        ctx.globalAlpha = alpha;
        ctx.beginPath();
        roundRectPath(ctx, lx - 5, ly - 2, tw + 10, 19, 5);
        ctx.fillStyle = 'rgba(9, 13, 21, 0.82)';
        ctx.fill();
        ctx.fillStyle = '#e6edf7';
        ctx.textBaseline = 'middle';
        ctx.fillText(label, lx, ly + 8);
        ctx.globalAlpha = 1;

        st.pinScreen.push({ name: pin.region, x, y });
      }
    };

    let raf = 0;
    let running = false;
    let onScreen = true;
    let lastT = 0;
    const start = () => {
      if (running || !onScreen) return;
      running = true;
      lastT = 0;
      raf = requestAnimationFrame(tick);
    };
    const stop = () => {
      running = false;
      cancelAnimationFrame(raf);
    };
    const io = new IntersectionObserver((entries) => {
      onScreen = entries[0]?.isIntersecting !== false;
      if (onScreen) start();
      else stop();
    });
    io.observe(wrap);
    const tick = (now) => {
      const dt = lastT ? Math.min(0.05, (now - lastT) / 1000) : 0;
      lastT = now;
      const st2 = stateRef.current;

      if (!st2.dragging) {
        const [vx, vy] = st2.velocity;
        if (Math.abs(vx) > 0.5 || Math.abs(vy) > 0.5) {
          st2.rotation[0] += vx * dt;
          st2.rotation[1] = clampLat(st2.rotation[1] + vy * dt);
          const decay = Math.pow(0.5, (dt * 1000) / INERTIA_HALF_LIFE_MS);
          st2.velocity = [vx * decay, vy * decay];
        } else if (now - st2.lastInteract > IDLE_RESUME_MS) {
          st2.rotation[0] += AUTO_ROTATE_DEG_PER_SEC * dt;
        }
      }

      draw(now);
      if (running) raf = requestAnimationFrame(tick);
    };
    start();

    const degPerPx = () => {
      const [w, h] = st.size;
      const radius = Math.max(40, Math.min(w, h) / 2 - 14);
      return 180 / (Math.PI * radius);
    };

    let down = null;
    const moves = [];

    const onDown = (e) => {
      if (down) return;
      down = { x: e.clientX, y: e.clientY, startX: e.clientX, startY: e.clientY, t: performance.now() };
      st.dragging = true;
      st.velocity = [0, 0];
      moves.length = 0;
      canvas.setPointerCapture?.(e.pointerId);
    };

    const onMove = (e) => {
      if (!down || !st.dragging) return;
      const dx = e.clientX - down.x;
      const dy = e.clientY - down.y;
      const k = degPerPx();
      const dlon = dx * k;
      const dlat = -dy * k;
      st.rotation[0] += dlon;
      st.rotation[1] = clampLat(st.rotation[1] + dlat);
      down.x = e.clientX;
      down.y = e.clientY;
      const now = performance.now();
      moves.push({ t: now, dlon, dlat });
      while (moves.length && now - moves[0].t > 120) moves.shift();
      st.lastInteract = now;
      setHintVisible(false);
    };

    const onUp = (e) => {
      if (!down) return;
      st.dragging = false;
      const now = performance.now();
      st.lastInteract = now;

      const travel = Math.hypot(e.clientX - down.startX, e.clientY - down.startY);
      const wasTap = travel < TAP_SLOP_PX && now - down.t < 450;
      if (wasTap) {
        const rect = canvas.getBoundingClientRect();
        const px = e.clientX - rect.left;
        const py = e.clientY - rect.top;
        let hit = null;
        let best = 26;
        for (const p of st.pinScreen) {
          const d = Math.hypot(p.x - px, p.y - py);
          if (d < best) {
            best = d;
            hit = p.name;
          }
        }
        setSelectedName((prev) => {
          if (!hit) return null;
          return prev === hit ? null : hit;
        });
      } else {
        let vx = 0;
        let vy = 0;
        let span = 0;
        if (moves.length > 1) {
          span = (moves[moves.length - 1].t - moves[0].t) / 1000;
          if (span > 0.02) {
            const sumX = moves.reduce((a, m) => a + m.dlon, 0);
            const sumY = moves.reduce((a, m) => a + m.dlat, 0);
            vx = sumX / span;
            vy = sumY / span;
            const speed = Math.hypot(vx, vy);
            const cap = 240;
            if (speed > cap) {
              vx *= cap / speed;
              vy *= cap / speed;
            }
          }
        }
        st.velocity = [vx, vy];
      }
      down = null;
    };

    canvas.addEventListener('pointerdown', onDown);
    canvas.addEventListener('pointermove', onMove);
    canvas.addEventListener('pointerup', onUp);
    canvas.addEventListener('pointercancel', onUp);

    return () => {
      stop();
      io.disconnect();
      ro.disconnect();
      canvas.removeEventListener('pointerdown', onDown);
      canvas.removeEventListener('pointermove', onMove);
      canvas.removeEventListener('pointerup', onUp);
      canvas.removeEventListener('pointercancel', onUp);
    };
  }, []);

  const selected = selectedName
    ? pinsRef.current.find((p) => p.region === selectedName)
    : null;

  return (
    <div className="globe-wrap" ref={wrapRef}>
      <canvas ref={canvasRef} className="world-map-canvas" />
      {selected && (
        <div className="globe-tip">
          <div className="globe-tip-head">
            <strong>{selected.region}</strong>
            <span style={{ color: selected.temp.color }}>
              {selected.score}分 · {selected.temp.word}
            </span>
          </div>
          <p className="globe-tip-body">{selected.conclusion}</p>
        </div>
      )}
      {hintVisible && <div className="globe-hint">拖动可旋转</div>}
    </div>
  );
}
