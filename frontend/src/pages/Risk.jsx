import { useState } from 'react';
import { LineChart } from '../charts.jsx';
import { api, count, dec1, money, pct, signedPct, tone } from '../lib.js';
import { Empty, Notice, TaskStatus, Tile, useTask } from '../ui.jsx';

/* [kunci, label, min, maks, langkah] */
const FIELDS = [
  ['odds', 'Odds desimal', 1.01, 100, 0.01],
  ['p_model', 'Peluang menurut model (%)', 0.1, 99.9, 0.1],
  ['p_true', 'Peluang sebenarnya (%)', 0.1, 99.9, 0.1],
  ['n_bets', 'Jumlah taruhan', 10, 5000, 1],
  ['bets_per_day', 'Taruhan per hari', 1, 20, 1],
  ['initial_bankroll', 'Modal awal (Rp)', 1, 1e13, 'any'],
  ['paths', 'Jumlah jalur simulasi', 100, 5000, 1],
  ['seed', 'Seed acak', 0, 2147483648, 1],
];

export default function Risk({ status }) {
  const [form, setForm] = useState({
    odds: '2.1', p_model: '52', p_true: '47', n_bets: '500', bets_per_day: '3',
    initial_bankroll: String(status.initial_bankroll || 1000000), paths: '2000', seed: '1',
  });
  const [result, setResult] = useState(null);
  const task = useTask();

  const submit = (event) => {
    event.preventDefault();
    const body = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, Number(v)]));
    body.p_model /= 100;
    body.p_true /= 100;
    task.run('Menjalankan simulasi Monte Carlo…', async () => {
      setResult(null);
      setResult({ ...(await api('/api/risk-sim', body)), initial: body.initial_bankroll });
    });
  };

  const final = (result && result.final) || {};
  const drawdown = (result && result.max_drawdown) || {};
  const points = ((result && result.points) || []).map((p) => ({
    x: p.bet, y: p.p50, outer: [p.p5, p.p95], inner: [p.p25, p.p75],
  }));

  return (
    <>
      <h2>Simulator risiko (Monte Carlo)</h2>
      <div className="card">
        <h3>Edge menurut model vs edge sebenarnya</h3>
        <p>Besar stake dihitung dari peluang menurut model (apa yang kita kira), sedangkan hasil laga diundi dari peluang sebenarnya (apa yang terjadi).
          Model bisa melihat edge positif padahal edge sebenarnya negatif; dalam kondisi itu bankroll cenderung turun walaupun aturan risiko dipatuhi.</p>
      </div>
      <form className="card" onSubmit={submit}>
        <div className="fields">
          {FIELDS.map(([key, label, min, max, step]) => (
            <label key={key}>{label}
              <input type="number" min={min} max={max} step={step} required value={form[key]}
                onChange={(e) => setForm({ ...form, [key]: e.target.value })} />
            </label>
          ))}
        </div>
        <div className="actions">
          <button type="submit" className="primary" disabled={task.busy}>Simulasikan risiko</button>
        </div>
      </form>
      <TaskStatus task={task} />
      {!result && !task.busy && <Empty>Belum ada hasil. Atur angka di atas lalu jalankan.</Empty>}
      {result && (
        <>
          {!result.eligible && (
            <Notice level="warning">Edge menurut model di luar rentang yang dipakai ({pct(result.min_edge)} {result.max_edge ? `sampai ${pct(result.max_edge)}` : 'ke atas'}), sehingga tidak ada taruhan sama sekali (garis datar).</Notice>
          )}
          <div className="tiles">
            <Tile label="Edge menurut model" value={signedPct(result.edge_model)} cls={tone(result.edge_model)} />
            <Tile label="Edge sebenarnya" value={signedPct(result.edge_true)} cls={tone(result.edge_true)} />
            <Tile label="Stake per taruhan" value={pct(result.stake_fraction)} sub="dari bankroll, sesudah 0,25 Kelly dan batas maksimum" />
            <Tile label="Peluang rugi" value={pct(result.prob_loss)} />
            <Tile label="Bankroll akhir median" value={money(final.p50)} sub={`p5 ${money(final.p5)} · p95 ${money(final.p95)}`} />
            <Tile label="Rata-rata bankroll akhir" value={money(final.mean)} />
            <Tile label="Max drawdown median" value={pct(drawdown.p50)} sub={`p95: ${pct(drawdown.p95)}`} />
            <Tile label="Peluang drawdown > 20%" value={pct(result.prob_drawdown_over_20)} />
            <Tile label="Hari terkena stop-loss" value={dec1(result.stop_loss_days_mean)} sub="rata-rata per jalur" />
            <Tile label="Taruhan terpasang" value={dec1(result.bets_placed_mean)} sub="rata-rata per jalur" />
          </div>
          <div className="card">
            <h3>Rentang bankroll</h3>
            <div className="legend">
              <span><i />Median (p50)</span><span><i className="area inner" />p25–p75</span><span><i className="area" />p5–p95</span>
            </div>
            <LineChart points={points} baseline={result.initial} label="Grafik pita persentil bankroll menurut urutan taruhan"
              xFormat={(x) => count(Math.round(x))}
              tip={(p) => `Taruhan ke-${count(p.x)}: median ${money(p.y)}, p5 ${money(p.outer[0])}, p95 ${money(p.outer[1])}`} />
            <p className="muted">Sumbu datar: urutan taruhan. 90% jalur simulasi berada di dalam pita p5–p95 pada setiap titik.</p>
          </div>
        </>
      )}
    </>
  );
}
