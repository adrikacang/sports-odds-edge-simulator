/* Grafik SVG ringan. Warna diatur lewat kelas CSS agar mengikuti mode gelap. */
import { useEffect, useRef, useState } from 'react';
import { compact, count, dateTime, formatTime, isNum, money, pct } from './lib.js';
import { Empty } from './ui.jsx';

function useWidth() {
  const ref = useRef(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const node = ref.current;
    if (!node) return undefined;
    const observer = new ResizeObserver(([entry]) => {
      if (entry.contentRect.width > 0) setWidth(Math.round(entry.contentRect.width));
    });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

function niceTicks(min, max, target) {
  if (min === max) { min -= Math.abs(min) * 0.05 || 1; max += Math.abs(max) * 0.05 || 1; }
  const raw = (max - min) / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].find((m) => m * mag >= raw) * mag;
  const ticks = [];
  for (let v = Math.floor(min / step) * step; v < max + step * 0.999; v += step) ticks.push(v);
  return ticks;
}

/*
 * points: [{x, y, outer?: [lo, hi], inner?: [lo, hi]}] terurut menurut x.
 * baseline: garis putus-putus (modal awal).
 */
export function LineChart({ points, baseline, xFormat, tip, label }) {
  const [ref, width] = useWidth();
  const [active, setActive] = useState(null);
  const data = points.filter((p) => isNum(p.x) && isNum(p.y));

  const W = Math.max(width, 260);
  const H = 280;
  const m = { l: 68, r: 12, t: 12, b: 28 };
  let body = null;

  if (data.length && width) {
    let lo = isNum(baseline) ? baseline : data[0].y;
    let hi = lo;
    for (const p of data) {
      for (const v of [p.y, ...(p.outer || [])]) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    }
    const ticks = niceTicks(lo, hi, 4);
    const y0 = ticks[0];
    const y1 = ticks[ticks.length - 1];
    const x0 = data[0].x;
    const x1 = data[data.length - 1].x;
    const px = (v) => m.l + (x1 === x0 ? 0.5 : (v - x0) / (x1 - x0)) * (W - m.l - m.r);
    const py = (v) => m.t + (1 - (v - y0) / (y1 - y0)) * (H - m.t - m.b);
    const line = (get) => data.map((p, i) => `${i ? 'L' : 'M'}${px(p.x).toFixed(1)},${py(get(p)).toFixed(1)}`).join('');
    const band = (key) => (data.every((p) => p[key])
      ? `${line((p) => p[key][1])}${[...data].reverse().map((p) => `L${px(p.x).toFixed(1)},${py(p[key][0]).toFixed(1)}`).join('')}Z`
      : null);
    const nx = x1 === x0 ? 1 : W < 480 ? 3 : 5;
    const xTicks = Array.from({ length: nx }, (_, i) => (nx === 1 ? x0 : x0 + ((x1 - x0) * i) / (nx - 1)));
    const index = active === null ? null : Math.min(active, data.length - 1);
    const point = index === null ? null : data[index];

    const pointer = (event) => {
      const rect = event.currentTarget.getBoundingClientRect();
      const x = ((event.clientX - rect.left) / rect.width) * W;
      let best = 0;
      data.forEach((p, i) => { if (Math.abs(px(p.x) - x) < Math.abs(px(data[best].x) - x)) best = i; });
      setActive(best);
    };
    const keys = (event) => {
      const at = index === null ? data.length - 1 : index;
      const moves = { ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: data.length - 1 };
      if (event.key in moves) {
        event.preventDefault();
        setActive(Math.max(0, Math.min(data.length - 1, moves[event.key])));
      }
      if (event.key === 'Escape') setActive(null);
    };

    body = (
      <>
        <svg viewBox={`0 0 ${W} ${H}`} role="img" tabIndex={0} aria-label={label}
          onPointerMove={pointer} onPointerDown={pointer} onPointerLeave={() => setActive(null)}
          onFocus={() => setActive((a) => (a === null ? data.length - 1 : a))} onBlur={() => setActive(null)} onKeyDown={keys}>
          {ticks.map((v) => (
            <g key={v}>
              <line className="gridline" x1={m.l} x2={W - m.r} y1={py(v)} y2={py(v)} />
              <text x={m.l - 8} y={py(v) + 4} textAnchor="end">{compact(v)}</text>
            </g>
          ))}
          {xTicks.map((v, i) => (
            <text key={i} x={px(v)} y={H - 8} textAnchor={nx === 1 ? 'middle' : i === 0 ? 'start' : i === nx - 1 ? 'end' : 'middle'}>{xFormat(v)}</text>
          ))}
          {band('outer') && <path className="band" d={band('outer')} />}
          {band('inner') && <path className="band inner" d={band('inner')} />}
          {isNum(baseline) && <line className="baseline" x1={m.l} x2={W - m.r} y1={py(baseline)} y2={py(baseline)} />}
          <path className="series" d={line((p) => p.y)} />
          {data.length === 1 && <circle className="dot" cx={px(x0)} cy={py(data[0].y)} r="4" />}
          {point && (
            <g>
              <line className="guide" x1={px(point.x)} x2={px(point.x)} y1={m.t} y2={H - m.b} />
              <circle className="dot" cx={px(point.x)} cy={py(point.y)} r="4" />
            </g>
          )}
        </svg>
        <p className="readout" aria-live="polite">
          {point ? tip(point) : 'Arahkan kursor atau sentuh grafik; dengan keyboard gunakan tombol panah.'}
        </p>
      </>
    );
  }

  return <div className="chart" ref={ref}>{data.length ? body : <Empty>Tidak ada data untuk grafik.</Empty>}</div>;
}

export const bankrollTip = (format) => (p) => `${format(p.x)} · ${money(p.y)}`;

const DAY = { day: '2-digit', month: 'short' };
const DAY_HOUR = { ...DAY, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' };

/* Bankroll akun setelah tiap taruhan selesai. Rentang di bawah 4 hari memakai jam, agar label tanggalnya tidak berulang. */
export function BankrollCurve({ account }) {
  const points = account.equity.map((p) => ({ x: Date.parse(p.t), y: p.bankroll }));
  if (!points.length) return <Empty>Belum ada taruhan yang selesai.</Empty>;
  const short = points[points.length - 1].x - points[0].x < 4 * 24 * 60 * 60 * 1000;
  return (
    <LineChart points={points} baseline={account.initial_bankroll} label="Grafik bankroll setelah tiap taruhan selesai"
      xFormat={(x) => formatTime(x, short ? DAY_HOUR : DAY)} tip={bankrollTip(dateTime)} />
  );
}

export function CalibrationChart({ calibration }) {
  const [ref, width] = useWidth();
  const clean = (list) => (list || []).filter((p) => isNum(p.p_mean) && isNum(p.observed)).sort((a, b) => a.p_mean - b.p_mean);
  const series = [
    { name: 'Odds closing', cls: 'cmp', list: clean(calibration && calibration.closing) },
    { name: 'Model', cls: 'main', list: clean(calibration && calibration.model) },
  ];
  const has = series.some((item) => item.list.length);

  const W = Math.max(Math.min(width, 440), 260);
  const m = { l: 48, r: 16, t: 12, b: 44 };
  const px = (v) => m.l + v * (W - m.l - m.r);
  const py = (v) => m.t + (1 - v) * (W - m.t - m.b);
  const ticks = [0, 0.25, 0.5, 0.75, 1];

  return (
    <div className="chart" ref={ref}>
      {!has && <Empty>Tidak ada data kalibrasi.</Empty>}
      {has && width > 0 && (
        <svg className="square" viewBox={`0 0 ${W} ${W}`} role="img" aria-label="Grafik kalibrasi: peluang prediksi dibanding frekuensi kejadian nyata">
          {ticks.map((v) => (
            <g key={v}>
              <line className="gridline" x1={m.l} x2={W - m.r} y1={py(v)} y2={py(v)} />
              <text x={m.l - 6} y={py(v) + 4} textAnchor="end">{v * 100}%</text>
              <text x={px(v)} y={W - m.b + 18} textAnchor="middle">{v * 100}%</text>
            </g>
          ))}
          <text x={(m.l + W - m.r) / 2} y={W - 6} textAnchor="middle">Peluang prediksi</text>
          <text transform={`translate(12 ${(m.t + W - m.b) / 2}) rotate(-90)`} textAnchor="middle">Frekuensi nyata</text>
          <line className="baseline" x1={px(0)} y1={py(0)} x2={px(1)} y2={py(1)} />
          {series.map(({ name, cls, list }) => (
            <g key={name} className={cls}>
              <path className="cal-line" d={list.map((p, i) => `${i ? 'L' : 'M'}${px(p.p_mean)},${py(p.observed)}`).join('')} />
              {list.map((p, i) => {
                const title = <title>{`${name}: prediksi ${pct(p.p_mean)}, nyata ${pct(p.observed)}, n=${count(p.n)}`}</title>;
                return cls === 'main'
                  ? <circle key={i} className="mark" cx={px(p.p_mean)} cy={py(p.observed)} r="4">{title}</circle>
                  : <rect key={i} className="mark" x={px(p.p_mean) - 4} y={py(p.observed) - 4} width="8" height="8">{title}</rect>;
              })}
            </g>
          ))}
        </svg>
      )}
    </div>
  );
}

/* Batang horizontal; items: [{label, value (0..1), text}]. Teks tetap terbaca pembaca layar. */
export function BarChart({ items, label }) {
  const max = Math.max(...items.map((item) => item.value || 0), 0);
  return (
    <ol className="bars" aria-label={label}>
      {items.map((item) => (
        <li key={item.label}>
          <span className="bar-label">{item.label}</span>
          <span className="bar-track" aria-hidden="true"><span style={{ width: `${max > 0 ? (item.value / max) * 100 : 0}%` }} /></span>
          <span className="bar-value">{item.text}</span>
        </li>
      ))}
    </ol>
  );
}
