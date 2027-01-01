import { useState } from 'react';
import { CalibrationChart, LineChart, bankrollTip } from '../charts.jsx';
import { MODEL, SEL, STATUS, api, count, dateOnly, dateTime, dec4, downloadCsv, formatTime, money, odd, pct, signedMoney, signedPct, tone } from '../lib.js';
import { Empty, Notice, Table, TaskStatus, Tile, useTask } from '../ui.jsx';

const PAGE_SIZE = 25;
const REASONS = { edge: 'edge kurang', confidence: 'keyakinan rendah', stop_loss: 'stop-loss', exposure: 'batas eksposur', odds: 'odds tidak tersedia', stake: 'stake terlalu kecil' };
const CSV = ['kickoff', 'league', 'home', 'away', 'selection', 'odds', 'closing_odds', 'clv', 'p_model', 'p_market', 'edge', 'stake', 'score', 'result', 'pnl', 'bankroll_after'];

function Bets({ run }) {
  const [page, setPage] = useState(0);
  const bets = run.bets || [];
  const pages = Math.max(1, Math.ceil(bets.length / PAGE_SIZE));
  return (
    <div className="card">
      <div className="toolbar">
        <h3>Daftar taruhan</h3>
        <button type="button" disabled={!bets.length} onClick={() => downloadCsv(`${run.run_id || 'simulasi'}.csv`, CSV, bets)}>Ekspor CSV</button>
      </div>
      {!bets.length ? <Empty>Tidak ada taruhan yang memenuhi aturan.</Empty> : (
        <>
          <Table caption="Daftar taruhan simulasi" rows={bets.slice(page * PAGE_SIZE, (page + 1) * PAGE_SIZE)} columns={[
            { label: 'Kickoff', get: (b) => dateTime(b.kickoff) },
            { label: 'Liga', get: (b) => b.league },
            { label: 'Laga', get: (b) => `${b.home} vs ${b.away}` },
            { label: 'Pilihan', get: (b) => SEL[b.selection] || b.selection },
            { label: 'Odds', num: true, get: (b) => odd(b.odds) },
            { label: 'Closing', num: true, get: (b) => odd(b.closing_odds) },
            { label: 'CLV', num: true, get: (b) => signedPct(b.clv) },
            { label: 'P model', num: true, get: (b) => pct(b.p_model) },
            { label: 'P pasar', num: true, get: (b) => pct(b.p_market) },
            { label: 'Edge', num: true, get: (b) => signedPct(b.edge) },
            { label: 'Stake', num: true, get: (b) => money(b.stake) },
            { label: 'Skor', get: (b) => b.score || '–' },
            { label: 'Hasil', get: (b) => STATUS[b.result] || b.result },
            { label: 'Laba/rugi', num: true, get: (b) => signedMoney(b.pnl), tone: (b) => tone(b.pnl) },
            { label: 'Bankroll', num: true, get: (b) => money(b.bankroll_after) },
          ]} />
          <div className="pager">
            <button type="button" disabled={page === 0} onClick={() => setPage(page - 1)}>Sebelumnya</button>
            <span aria-live="polite">Halaman {page + 1} dari {pages} ({count(bets.length)} taruhan)</span>
            <button type="button" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>Berikutnya</button>
          </div>
        </>
      )}
    </div>
  );
}

function Results({ run }) {
  const sum = run.summary || {};
  const verdict = sum.verdict || {};
  const level = ['good', 'warning', 'bad'].includes(verdict.level) ? verdict.level : 'warning';
  const skipped = sum.skipped || {};
  const equity = (run.equity || []).map((p) => ({ x: Date.parse(p.t), y: p.bankroll }));
  return (
    <>
      <Notice level={level}>
        <h3>{verdict.title || 'Hasil simulasi'}</h3>
        <p>{verdict.detail}</p>
      </Notice>
      {run.synthetic && <Notice level="warning"><strong>Data sintetis. </strong>Hasil ini bukan bukti adanya edge di pasar nyata.</Notice>}
      <div className="tiles">
        <Tile label="Bankroll akhir" value={money(sum.final_bankroll)} sub={`Modal awal ${money(sum.initial_bankroll)}`} />
        <Tile label="Laba/rugi" value={signedMoney(sum.profit)} sub={`Pertumbuhan ${signedPct(sum.growth)}`} cls={tone(sum.profit)} />
        <Tile label="ROI" value={signedPct(sum.roi)} sub={`Interval 95%: ${pct(sum.roi_ci_low)} s.d. ${pct(sum.roi_ci_high)}`} cls={tone(sum.roi)} />
        <Tile label="CLV rata-rata" value={signedPct(sum.clv_mean)} sub={`Terhadap closing tanpa margin: ${signedPct(sum.clv_fair_mean)} · mengalahkan closing: ${pct(sum.clv_beat_rate)}`} cls={tone(sum.clv_mean)} />
        <Tile label="Hit rate" value={pct(sum.hit_rate)} sub={`${count(sum.wins)} menang`} />
        <Tile label="Max drawdown" value={pct(sum.max_drawdown)} sub="Penurunan terbesar dari puncak" />
        <Tile label="Brier model vs closing" value={`${dec4(sum.brier_model)} vs ${dec4(sum.brier_closing)}`}
          sub={`Makin kecil makin baik. Tanpa berita: ${dec4(sum.brier_model_no_news)}`} />
        <Tile label="Jumlah taruhan" value={count(sum.n_bets)} sub={`Dari ${count(sum.n_matches)} laga · total stake ${money(sum.total_staked)}`} />
      </div>
      <p className="muted">Dilewati: {Object.entries(REASONS).map(([k, label]) => `${label} ${count(skipped[k] || 0)}`).join(' · ')}</p>
      <div className="chart-grid">
        <div className="card">
          <h3>Pergerakan bankroll</h3>
          <LineChart points={equity} baseline={sum.initial_bankroll} label="Grafik bankroll hasil simulasi"
            xFormat={(x) => formatTime(x, { month: 'short', year: '2-digit' })} tip={bankrollTip(dateOnly)} />
          <p className="muted">Garis putus-putus = modal awal.</p>
        </div>
        <div className="card">
          <h3>Kalibrasi peluang</h3>
          <div className="legend"><span><i />Model</span><span><i className="cmp" />Odds closing</span></div>
          <CalibrationChart calibration={run.calibration} />
          <p className="muted">Makin dekat garis diagonal, makin akurat peluangnya.</p>
        </div>
      </div>
      <div className="card">
        <h3>Per liga</h3>
        {(run.by_league || []).length ? (
          <Table caption="Hasil per liga" rows={run.by_league} columns={[
            { label: 'Liga', get: (r) => r.league },
            { label: 'Taruhan', num: true, get: (r) => count(r.n_bets) },
            { label: 'Laba/rugi', num: true, get: (r) => signedMoney(r.profit), tone: (r) => tone(r.profit) },
            { label: 'ROI', num: true, get: (r) => signedPct(r.roi) },
            { label: 'CLV', num: true, get: (r) => signedPct(r.clv_mean) },
          ]} />
        ) : <Empty>Tidak ada data per liga.</Empty>}
      </div>
      <Bets run={run} />
    </>
  );
}

export default function Backtest({ status }) {
  const datasets = status.datasets || [];
  const models = status.models || {};
  const [datasetKey, setDatasetKey] = useState(datasets[0] ? datasets[0].key : '');
  const [excluded, setExcluded] = useState(() => new Set());
  const [form, setForm] = useState({
    soccer: (models.default && models.default.soccer) || '',
    basket: (models.default && models.default.basketball) || '',
    bankroll: String(status.initial_bankroll ?? ''),
    news: true, start: '', end: '',
  });
  const [run, setRun] = useState(null);
  const task = useTask();
  const dataset = datasets.find((d) => d.key === datasetKey) || datasets[0];
  const set = (key) => (e) => setForm({ ...form, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value });

  const submit = (event) => {
    event.preventDefault();
    const leagues = (dataset.leagues || []).map((l) => l.key).filter((k) => !excluded.has(k));
    if (!leagues.length) { task.fail('Pilih minimal satu liga.'); return; }
    if (form.start && form.end && form.start > form.end) { task.fail('Tanggal mulai harus sebelum tanggal akhir.'); return; }
    task.run('Menjalankan simulasi, mohon tunggu…', async () => {
      setRun(null);
      setRun(await api('/api/backtest', {
        dataset: dataset.key,
        leagues,
        soccer_model: form.soccer || undefined,
        basketball_model: form.basket || undefined,
        initial_bankroll: Number(form.bankroll),
        use_news: form.news,
        start_date: form.start || null,
        end_date: form.end || null,
      }));
    });
  };

  const leagueName = (key) => {
    const known = (status.leagues || []).find((l) => l.key === key);
    return known ? known.name : key;
  };
  const modelSelect = (label, key, sport) => (
    <label>{label}
      <select value={form[key]} onChange={set(key)}>
        {(models[sport] || []).map((m) => <option key={m} value={m}>{MODEL[m] || m}</option>)}
      </select>
    </label>
  );
  const dateInput = (label, key) => (
    <label>{label}
      <input type="date" value={form[key]} onChange={set(key)} min={(dataset.from || '').slice(0, 10)} max={(dataset.to || '').slice(0, 10)} />
    </label>
  );

  return (
    <>
      <h2>Simulasi historis (backtest)</h2>
      {!dataset ? <Empty>Belum ada dataset. Muat data liga di halaman Laga Mendatang.</Empty> : (
        <form className="card" onSubmit={submit}>
          <div className="fields">
            <label>Dataset
              <select value={dataset.key} onChange={(e) => {
                setDatasetKey(e.target.value);
                setExcluded(new Set());
                setForm({ ...form, start: '', end: '' });
              }}>
                {datasets.map((d) => <option key={d.key} value={d.key}>{d.label}</option>)}
              </select>
            </label>
            {modelSelect('Model sepak bola', 'soccer', 'soccer')}
            {modelSelect('Model basket', 'basket', 'basketball')}
            <label>Modal awal (Rp)
              <input type="number" min="1" step="any" inputMode="numeric" required value={form.bankroll} onChange={set('bankroll')} />
            </label>
            {dateInput('Tanggal mulai (opsional)', 'start')}
            {dateInput('Tanggal akhir (opsional)', 'end')}
          </div>
          <fieldset>
            <legend>Liga</legend>
            <div className="checks">
              {(dataset.leagues || []).map((l) => (
                <label key={l.key} className="check">
                  <input type="checkbox" checked={!excluded.has(l.key)} onChange={() => {
                    const next = new Set(excluded);
                    if (next.has(l.key)) next.delete(l.key); else next.add(l.key);
                    setExcluded(next);
                  }} />
                  {leagueName(l.key)} ({l.sport === 'soccer' ? 'sepak bola' : 'basket'}, {count(l.matches)} laga)
                </label>
              ))}
            </div>
          </fieldset>
          <label className="check"><input type="checkbox" checked={form.news} onChange={set('news')} /> Gunakan sinyal berita</label>
          <div className="actions">
            <button type="submit" className="primary" disabled={task.busy}>Jalankan simulasi</button>
            <span className="muted">Rentang data: {dateOnly(dataset.from)} – {dateOnly(dataset.to)}{dataset.synthetic ? ' · data sintetis' : ''}</span>
          </div>
        </form>
      )}
      <TaskStatus task={task} />
      {run ? <Results key={run.run_id} run={run} /> : !task.busy && <Empty>Belum ada hasil. Pilih pengaturan lalu jalankan simulasi.</Empty>}
    </>
  );
}
