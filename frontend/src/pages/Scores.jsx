import { useRef, useState } from 'react';
import { Outcome, ScoreActions } from '../actions.jsx';
import { Fixture, IfNow, LiveNote } from '../live.jsx';
import { BET_CSV, SOURCE, STATUS, api, count, dateTime, downloadCsv, money, odd, pct, pickName, signedMoney, signedPct, tone } from '../lib.js';
import { Empty, ErrorBox, Loading, Notice, Table, TaskStatus, Tile, useTask } from '../ui.jsx';

function ScoreForm({ bet, live, onDone }) {
  const task = useTask();
  const [home, setHome] = useState('');
  const [away, setAway] = useState('');
  const submit = (event) => {
    event.preventDefault();
    task.run('Menyimpan skor…', async () => {
      onDone(await api('/api/results', { match_id: bet.match_id, home_score: Number(home), away_score: Number(away) }));
    });
  };
  const input = (label, team, value, set) => (
    <label>{label}
      <input type="number" min="0" max="999" step="1" inputMode="numeric" required value={value}
        aria-label={`Skor ${team}`} onChange={(e) => set(e.target.value)} />
    </label>
  );
  return (
    <form className="score-row" onSubmit={submit}>
      <div className="score-match">
        <Fixture bet={bet} live={live} />
        <div className="muted">{dateTime(bet.kickoff)}</div>
        <IfNow live={live} />
      </div>
      {input('Tuan rumah', bet.home, home, setHome)}
      {input('Tandang', bet.away, away, setAway)}
      <button type="submit" disabled={task.busy}>Simpan skor</button>
      <div className="full"><TaskStatus task={task} /></div>
    </form>
  );
}

export default function Scores({ status, account, accountError, loadAccount, applyAccount, onReset, live }) {
  const [filter, setFilter] = useState('');
  const [manual, setManual] = useState(null);
  const [notice, setNotice] = useState('');
  const [bankroll, setBankroll] = useState('');
  const [version, setVersion] = useState(0);
  const dialog = useRef(null);
  const reset = useTask();

  const all = (account && account.bets) || [];
  const bets = all.filter((b) => !filter || b.status === filter);
  const pending = [...new Map(all.filter((b) => b.status === 'pending').map((b) => [b.match_id, b])).values()]
    .sort((a, b) => Date.parse(a.kickoff) - Date.parse(b.kickoff));
  const sum = (account && account.summary) || {};
  const today = (account && account.today) || {};

  const openReset = () => {
    setBankroll(String((account && account.initial_bankroll) || status.initial_bankroll || 1000000));
    reset.clear();
    dialog.current.showModal();
  };
  const submitReset = (event) => {
    event.preventDefault();
    reset.run('Mereset akun…', async () => {
      const data = await api('/api/account/reset', { initial_bankroll: Number(bankroll) });
      dialog.current.close();
      setManual(null);
      setVersion((v) => v + 1);
      setNotice('Akun simulasi baru sudah dibuat.');
      onReset(data);
    });
  };

  return (
    <>
      <h2>Cek skor dan akun simulasi</h2>
      <ScoreActions key={version} applyAccount={applyAccount} loadAccount={loadAccount}>
        <button type="button" onClick={loadAccount}>Segarkan akun</button>
        <button type="button" className="danger" onClick={openReset}>Reset akun</button>
      </ScoreActions>
      {notice && <Notice level="good" role="status">{notice}</Notice>}
      <Outcome result={manual} />
      {accountError && <ErrorBox error={accountError} retry={loadAccount} />}
      {!account && !accountError && <Loading>Memuat akun…</Loading>}

      {account && (
        <>
          <div className="tiles">
            <Tile label="Bankroll" value={money(account.bankroll)} sub={`Modal awal ${money(account.initial_bankroll)}`} />
            <Tile label="Tersedia" value={money(account.available)} />
            <Tile label="Eksposur terbuka" value={money(account.open_exposure)} sub={`${count(sum.pending)} taruhan menunggu`} />
            <Tile label="Eksposur hari ini" value={money(today.exposure)} sub={`Laba/rugi terealisasi ${signedMoney(today.realized_pnl)}`} />
            <Tile label="Stop-loss harian" value={today.stop_loss_active ? 'Aktif' : 'Tidak aktif'} cls={today.stop_loss_active ? 'neg' : ''}
              sub={today.stop_loss_active ? 'Taruhan baru hari ini ditahan' : 'Taruhan baru diizinkan'} />
            <Tile label="ROI" value={signedPct(sum.roi)} sub={`Laba/rugi ${signedMoney(sum.profit)}`} cls={tone(sum.roi)} />
            <Tile label="CLV rata-rata" value={signedPct(sum.clv_mean)} cls={tone(sum.clv_mean)} />
            <Tile label="Menang / kalah" value={`${count(sum.wins)} / ${count(sum.losses)}`} sub={`Hit rate ${pct(sum.hit_rate)} · ${count(sum.n_bets)} taruhan`} />
          </div>

          {pending.length > 0 && (
            <div className="card">
              <h3>Input skor manual</h3>
              <p className="muted">Isi hanya skor yang sudah pasti. Sepak bola: skor menit ke-90, tanpa perpanjangan waktu dan adu penalti. Basket: skor akhir, termasuk overtime.</p>
              {pending.map((bet) => (
                <ScoreForm key={bet.match_id} bet={bet} live={live.bets[bet.id]} onDone={(res) => { setManual(res); applyAccount(res.account); }} />
              ))}
              <LiveNote live={live} />
            </div>
          )}

          <div className="card">
            <div className="toolbar">
              <h3>Taruhan virtual</h3>
              <label>Status
                <select value={filter} onChange={(e) => setFilter(e.target.value)}>
                  <option value="">Semua</option>
                  {Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
                </select>
              </label>
              <button type="button" disabled={!bets.length} onClick={() => downloadCsv('taruhan-virtual.csv', BET_CSV, bets)}>Ekspor CSV</button>
            </div>
            {!bets.length ? (
              <Empty>{all.length ? 'Tidak ada taruhan dengan status ini.' : 'Belum ada taruhan virtual. Pasang dari halaman Laga Mendatang.'}</Empty>
            ) : (
              <Table caption="Taruhan virtual" rows={bets} rowKey={(b) => b.id} columns={[
                { label: 'Kickoff', get: (b) => dateTime(b.kickoff) },
                { label: 'Liga', get: (b) => b.league },
                { label: 'Laga', get: (b) => `${b.home} vs ${b.away}` },
                { label: 'Pilihan', get: pickName },
                { label: 'Asal', get: (b) => SOURCE[b.source] },
                { label: 'Odds', num: true, get: (b) => odd(b.odds) },
                { label: 'Closing', num: true, get: (b) => odd(b.closing_odds) },
                { label: 'CLV', num: true, get: (b) => signedPct(b.clv) },
                { label: 'Edge', num: true, get: (b) => signedPct(b.edge) },
                { label: 'Stake', num: true, get: (b) => money(b.stake) },
                { label: 'Status', get: (b) => STATUS[b.status] || b.status },
                { label: 'Skor', get: (b) => b.score || '–' },
                { label: 'Laba/rugi', num: true, get: (b) => signedMoney(b.pnl), tone: (b) => tone(b.pnl) },
                { label: 'Alasan', wrap: true, get: (b) => b.alasan || '–' },
              ]} />
            )}
          </div>
        </>
      )}

      <dialog ref={dialog} aria-labelledby="reset-title">
        <form onSubmit={submitReset}>
          <h3 id="reset-title">Reset akun simulasi?</h3>
          <p>Akun simulasi baru akan dibuat dan akun lama diarsipkan.</p>
          <label>Modal awal baru (Rp)
            <input type="number" min="1" step="any" required value={bankroll} onChange={(e) => setBankroll(e.target.value)} />
          </label>
          <TaskStatus task={reset} />
          <div className="actions">
            <button type="button" autoFocus onClick={() => dialog.current.close()}>Batal</button>
            <button type="submit" className="danger" disabled={reset.busy}>Ya, reset akun</button>
          </div>
        </form>
      </dialog>
    </>
  );
}
