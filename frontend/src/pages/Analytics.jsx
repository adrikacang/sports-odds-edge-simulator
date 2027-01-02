import { useCallback, useEffect, useState } from 'react';
import { BankrollCurve } from '../charts.jsx';
import { BET_CSV, SEL, SOURCE, STATUS, api, count, dateOnly, dateTime, dec1, downloadCsv, isNum, money, odd, pct, pickName, signedMoney, signedPct, tone } from '../lib.js';
import { Empty, ErrorBox, Loading, Notice, PagedTable, Table, Tile } from '../ui.jsx';

const GROUPS = { source: 'Asal taruhan', league: 'Liga', selection: 'Hasil yang dipilih', odds: 'Besar odds' };

const groupName = (group, key) => (group === 'source' ? SOURCE[key] : group === 'selection' ? SEL[key] : key) || key;

const accountName = (a) => `${a.active ? 'Akun aktif' : 'Arsip'}, modal ${money(a.initial_bankroll)}, sejak ${dateOnly(a.created_at)}`;

const RESULT = [
  { label: 'Menang / kalah', num: true, get: (s) => `${count(s.wins)} / ${count(s.losses)}` },
  { label: 'Laba/rugi', num: true, get: (s) => signedMoney(s.profit), tone: (s) => tone(s.profit) },
  { label: 'ROI', num: true, get: (s) => signedPct(s.roi), tone: (s) => tone(s.roi) },
  { label: 'CLV', num: true, get: (s) => signedPct(s.clv_mean), tone: (s) => tone(s.clv_mean) },
];

function Breakdown({ account }) {
  const [group, setGroup] = useState('source');
  const { vetoed } = account;
  const rows = [
    ...account.groups[group].map((row) => ({ ...row, name: groupName(group, row.key) })),
    ...(group === 'source' && vetoed.n_bets > 0 ? [{ ...vetoed, key: 'vetoed', name: 'Ditolak sentimen*' }] : []),
  ];
  return (
    <div className="card">
      <div className="toolbar">
        <h3>Rincian kinerja</h3>
        <label>Kelompokkan menurut
          <select value={group} onChange={(e) => setGroup(e.target.value)}>
            {Object.entries(GROUPS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
      </div>
      <Table caption={`Kinerja menurut ${GROUPS[group].toLowerCase()}`} rows={rows} rowKey={(r) => r.key} columns={[
        { label: GROUPS[group], get: (r) => r.name },
        { label: 'Taruhan', num: true, get: (r) => count(r.n_bets) },
        { label: 'Menunggu', num: true, get: (r) => count(r.pending) },
        { label: 'Perkiraan menang', num: true, get: (r) => dec1(r.expected_wins) },
        ...RESULT,
      ]} />
      <p className="muted">
        Perkiraan menang: jumlah taruhan yang seharusnya menang bila peluang model benar. Bila kenyataannya terus di bawah angka itu, model terlalu yakin.
        {group === 'source' && vetoed.n_bets > 0 && ' *Dihitung seandainya tetap dipasang dengan jumlah sama rata.'}
      </p>
    </div>
  );
}

function History({ account }) {
  const [filter, setFilter] = useState({ league: '', source: '', status: '' });
  const bets = account.bets.filter((b) => Object.entries(filter).every(([key, value]) => !value || b[key] === value));
  const options = (key, names = {}) => [...new Set(account.bets.map((b) => b[key]))].sort().map((v) => [v, names[v] || v]);
  const select = (key, label, all, items) => (
    <label>{label}
      <select value={filter[key]} onChange={(e) => setFilter({ ...filter, [key]: e.target.value })}>
        <option value="">{all}</option>
        {items.map(([value, name]) => <option key={value} value={value}>{name}</option>)}
      </select>
    </label>
  );
  return (
    <div className="card">
      <div className="toolbar">
        <h3>Riwayat taruhan</h3>
        {select('league', 'Liga', 'Semua liga', options('league'))}
        {select('source', 'Asal', 'Semua', options('source', SOURCE))}
        {select('status', 'Status', 'Semua', options('status', STATUS))}
        <button type="button" disabled={!bets.length} onClick={() => downloadCsv(`riwayat-taruhan-akun-${account.id}.csv`, BET_CSV, bets)}>Ekspor CSV</button>
      </div>
      {!bets.length ? <Empty>{account.bets.length ? 'Tidak ada taruhan yang cocok dengan saringan ini.' : 'Belum ada taruhan virtual di akun ini.'}</Empty> : (
        <PagedTable caption="Riwayat taruhan virtual" unit="taruhan" rows={bets} rowKey={(b) => b.id} columns={[
          { label: 'Kickoff', get: (b) => dateTime(b.kickoff) },
          { label: 'Laga', wrap: true, get: (b) => <>{b.home} vs {b.away}<div className="muted">{b.league}</div></> },
          { label: 'Pilihan', get: (b) => <>{pickName(b)}<div className="muted">{SOURCE[b.source]}</div></> },
          { label: 'Odds', num: true, get: (b) => odd(b.odds) },
          { label: 'Closing', num: true, get: (b) => odd(b.closing_odds) },
          { label: 'CLV', num: true, get: (b) => signedPct(b.clv), tone: (b) => tone(b.clv) },
          { label: 'Stake', num: true, get: (b) => money(b.stake) },
          { label: 'Status', get: (b) => STATUS[b.status] || b.status },
          { label: 'Skor', get: (b) => b.score || '–' },
          { label: 'Laba/rugi', num: true, get: (b) => signedMoney(b.pnl), tone: (b) => tone(b.pnl) },
        ]} />
      )}
    </div>
  );
}

function Report({ account }) {
  const sum = account.summary;
  return (
    <>
      {account.verdict && (
        <Notice level={account.verdict.level}><strong>{account.verdict.title}.</strong> {account.verdict.detail}</Notice>
      )}
      <div className="tiles">
        <Tile label="Bankroll virtual" value={money(account.bankroll)} sub={`Laba/rugi ${signedMoney(sum.profit)}`} />
        <Tile label="ROI" value={signedPct(sum.roi)} cls={tone(sum.roi)}
          sub={isNum(sum.roi_ci_low) ? `Rentang 95%: ${signedPct(sum.roi_ci_low)} sampai ${signedPct(sum.roi_ci_high)}` : 'Rentang 95% butuh minimal dua taruhan selesai'} />
        <Tile label="Menang / kalah" value={`${count(sum.wins)} / ${count(sum.losses)}`}
          sub={isNum(sum.expected_wins) ? `Model memperkirakan ${dec1(sum.expected_wins)} menang` : `Hit rate ${pct(sum.hit_rate)}`} />
        <Tile label="CLV rata-rata" value={signedPct(sum.clv_mean)} cls={tone(sum.clv_mean)}
          sub={sum.clv_count ? `Dari ${count(sum.clv_count)} taruhan, ${pct(sum.clv_beat_rate)} di atas pasar` : 'Belum ada closing odds'} />
        <Tile label="Penurunan terdalam" value={pct(sum.max_drawdown)} sub="Dari puncak bankroll" />
      </div>

      <div className="chart-grid">
        <div className="card">
          <h3>Perjalanan bankroll</h3>
          <BankrollCurve account={account} />
        </div>
        <div className="card reading">
          <h3>Membaca CLV dan ROI</h3>
          <p><strong>CLV</strong> membandingkan odds yang diambil dengan odds terakhir sebelum kickoff. Contoh: ambil 2,20, pasar menutup di 2,00, CLV-nya +10%. Sebelum kickoff angkanya masih sementara.</p>
          <p>CLV tidak tergantung skor akhir, jadi lebih cepat menunjukkan apakah pilihannya memang lebih baik daripada pasar. CLV yang terus negatif berarti harganya selalu kalah bagus, walaupun sedang untung.</p>
          <p><strong>ROI</strong> adalah laba dibagi total stake. Pada ratusan taruhan pertama nilainya masih banyak ditentukan keberuntungan.</p>
        </div>
      </div>

      <Breakdown account={account} />

      <div className="card">
        <h3>Riwayat per hari</h3>
        {account.daily.length ? (
          <PagedTable caption="Kinerja per hari laga" unit="hari" size={7} rows={account.daily} rowKey={(d) => d.date} columns={[
            { label: 'Hari laga', get: (d) => dateOnly(d.date) },
            { label: 'Selesai', num: true, get: (d) => count(d.settled) },
            { label: 'Total stake', num: true, get: (d) => money(d.staked) },
            ...RESULT,
            { label: 'Bankroll akhir', num: true, get: (d) => money(d.bankroll) },
          ]} />
        ) : <Empty>Belum ada taruhan yang selesai.</Empty>}
      </div>

      <History account={account} />
    </>
  );
}

export default function Analytics({ active, resetVersion }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [chosen, setChosen] = useState(null);

  const load = useCallback(async () => {
    setError(null);
    try { setData(await api('/api/analytics')); } catch (problem) { setError(problem); }
  }, []);
  useEffect(() => { if (active) load(); }, [active, load]);
  useEffect(() => { setChosen(null); }, [resetVersion]); // akun baru langsung tampil

  const accounts = (data && data.accounts) || [];
  const account = accounts.find((a) => a.id === chosen) || accounts[0];
  return (
    <>
      <h2>Analytics</h2>
      {error && <ErrorBox error={error} retry={load} />}
      {!data && !error && <Loading>Memuat riwayat…</Loading>}
      {accounts.length > 1 && (
        <div className="card">
          <label>Akun simulasi
            <select value={account.id} onChange={(e) => setChosen(Number(e.target.value))}>
              {accounts.map((a) => <option key={a.id} value={a.id}>{accountName(a)}</option>)}
            </select>
          </label>
        </div>
      )}
      {account && <Report key={account.id} account={account} />}
    </>
  );
}
