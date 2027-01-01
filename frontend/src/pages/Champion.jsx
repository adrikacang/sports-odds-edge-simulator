import { useCallback, useEffect, useState } from 'react';
import { BarChart } from '../charts.jsx';
import { api, chance, count, dateTime, fairOdds, leagueDataState, loadingDataText, waitForLeagueData } from '../lib.js';
import { Empty, Notice, Table, TaskStatus, useTask } from '../ui.jsx';

const LEAGUE = 'UCL';
const SMALL = 0.005; // di bawah 0,5% disembunyikan dulu

const COLUMNS = [
  { label: 'Pos.', num: true, get: (t) => count(t.rank) },
  { label: 'Tim', get: (t) => t.team },
  { label: 'Poin', num: true, get: (t) => count(t.points) },
  { label: 'Peluang juara', num: true, get: (t) => <strong>{chance(t.p_title)}</strong> },
  { label: 'Odds wajar', num: true, get: (t) => fairOdds(t.fair_odds) },
  { label: 'Final', num: true, get: (t) => chance(t.p_final) },
  { label: 'Semifinal', num: true, get: (t) => chance(t.p_sf) },
  { label: 'Perempat final', num: true, get: (t) => chance(t.p_qf) },
  { label: '16 besar', num: true, get: (t) => chance(t.p_r16) },
  { label: '8 besar fase liga', num: true, get: (t) => chance(t.p_top8) },
];

function Forecast({ data }) {
  const [all, setAll] = useState(false);
  const teams = data.teams || [];
  const favourite = teams[0];
  const likely = teams.filter((t) => t.p_title >= SMALL);
  const shown = all || !likely.length ? teams : likely;

  return (
    <>
      <div className="card">
        <p className="lead">
          {data.champion
            ? <><strong>{data.champion}</strong> menjadi juara {data.name} {data.season}.</>
            : <>Favorit juara saat ini <strong>{favourite.team}</strong> dengan peluang {chance(favourite.p_title)} (odds wajar {fairOdds(favourite.fair_odds)}).</>}
        </p>
        <p className="muted">
          {data.stage_label} · {count(data.simulations)} simulasi · dihitung {dateTime(data.generated_at)}
          {data.next_kickoff ? ` · laga berikutnya ${dateTime(data.next_kickoff)}` : ''}
        </p>
      </div>

      {!data.champion && (
        <div className="card">
          <h3>Peluang juara, 10 teratas</h3>
          <BarChart label="Peluang juara 10 tim teratas"
            items={teams.slice(0, 10).map((t) => ({ label: t.team, value: t.p_title, text: chance(t.p_title) }))} />
        </div>
      )}

      <div className="card">
        <h3>Semua peluang per tim</h3>
        <p className="muted">Pos. adalah peringkat di fase liga saat ini. Kolom lain adalah peluang mencapai babak tersebut. Geser tabel ke samping untuk melihat semuanya.</p>
        <Table className="sticky-team" caption="Peluang per tim" rows={shown} rowKey={(t) => t.team} columns={COLUMNS} />
        {likely.length > 0 && likely.length < teams.length && (
          <div className="actions">
            <button type="button" aria-expanded={all} onClick={() => setAll(!all)}>
              {all ? 'Sembunyikan tim berpeluang di bawah 0,5%' : `Tampilkan semua ${teams.length} tim`}
            </button>
          </div>
        )}
      </div>
    </>
  );
}

export default function Champion({ setStatus, active }) {
  const [data, setData] = useState(null);
  const task = useTask();
  const { run } = task;

  /* refresh = true: minta server memuat data liga lebih dulu. */
  const load = useCallback((refresh = false) => run(refresh ? loadingDataText(LEAGUE) : 'Menghitung simulasi juara, mohon tunggu…', async () => {
    let waited = false;
    if (refresh) {
      await api('/api/data/refresh', { league: LEAGUE });
      await waitForLeagueData(LEAGUE);
      waited = true;
    }
    const get = () => api(`/api/champion?league=${LEAGUE}`);
    let next = await get();
    setData(next);
    /* Pemuatan mungkin sudah berjalan (halaman ditutup lalu dibuka lagi). */
    if (!waited && !(next.teams || []).length) {
      const state = await leagueDataState(LEAGUE).catch(() => null);
      if (state && state.state === 'running') {
        await waitForLeagueData(LEAGUE);
        next = await get();
        setData(next);
        waited = true;
      }
    }
    if (waited) {
      try { setStatus(await api('/api/status')); } catch { /* hasil tetap ditampilkan */ }
    }
  }), [run, setStatus]);

  /* Dihitung saat tab pertama dibuka; diulang hanya bila sebelumnya belum ada data. */
  const empty = data && !(data.teams || []).length;
  useEffect(() => { if (active && (!data || empty)) load(); }, [active]); // eslint-disable-line react-hooks/exhaustive-deps

  const teams = (data && data.teams) || [];

  return (
    <>
      <div className="hero">
        <h2>Prediksi juara Liga Champions{data && data.season ? ` ${data.season}` : ''}</h2>
        <button type="button" onClick={() => load()} disabled={task.busy}>Hitung ulang</button>
      </div>
      <TaskStatus task={task} />
      {data && data.note && <Notice level="warning">{data.note}</Notice>}
      {data && !teams.length && !task.busy && (
        <div className="card">
          <Empty>Data Liga Champions belum tersedia.</Empty>
          <div className="actions">
            <button type="button" className="primary" onClick={() => load(true)}>Muat data liga</button>
          </div>
        </div>
      )}
      {teams.length > 0 && <Forecast data={data} />}
      <div className="card">
        <h3>Apa itu odds wajar?</h3>
        <p>Odds wajar = 1 / peluang. Contoh: peluang 20% sama dengan odds wajar 5,00. Harga dari bandar baru menarik bila jelas lebih tinggi daripada angka ini.</p>
        <p className="muted">Aplikasi tidak punya sumber otomatis untuk odds juara, jadi tidak ada pembanding di halaman ini. Angka di atas adalah hasil simulasi model, bukan saran taruhan.</p>
      </div>
    </>
  );
}