import { BankrollCurve } from '../charts.jsx';
import { ScoreActions } from '../actions.jsx';
import { Fixture, IfNow, LiveNote } from '../live.jsx';
import { count, dec1, dateTime, formatTime, isNum, money, odd, pct, pickName, signedMoney, signedPct, tone } from '../lib.js';
import { Countdown, Empty, ErrorBox, Loading, Table, Tile, useNow } from '../ui.jsx';

function Meter({ label, used, limit, limitPct, note }) {
  const ratio = isNum(used) && limit > 0 ? used / limit : 0;
  const level = ratio >= 1 ? 'full' : ratio >= 0.75 ? 'high' : '';
  const text = `${money(used)} dari batas ${money(limit)} (${pct(limitPct)} bankroll awal hari), terpakai ${pct(ratio)}`;
  return (
    <div className="meter-block">
      <h4>{label}</h4>
      <div className={`meter ${level}`} role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={100}
        aria-valuenow={Math.round(Math.min(ratio, 1) * 100)} aria-valuetext={text}>
        <span style={{ width: `${Math.min(ratio, 1) * 100}%` }} />
      </div>
      <p className="muted">{text}. {note}</p>
    </div>
  );
}

const DAY = 24 * 60 * 60 * 1000;

/* Hitung mundur ke jadwal harian n8n. Jamnya dari config.yaml; jadwalnya sendiri ada di n8n. */
function NextRun({ automation }) {
  const now = useNow();
  let next = Date.parse(automation.next_run);
  while (next <= now) next += DAY; // halaman dibiarkan terbuka semalaman
  if (!automation.online) {
    return <p className="muted"><strong>n8n tidak menyala</strong>, jadi jadwal pukul {automation.daily_run.replace(':', '.')} tidak akan jalan. Nyalakan dengan jalankan_n8n.bat.</p>;
  }
  return (
    <p className="muted">
      n8n mencari berita dan memuat daftar laga baru {formatTime(next, { weekday: 'long', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })} WIB, <strong><Countdown to={next} /></strong> lagi. Komputer harus menyala dan tidak tidur.
    </p>
  );
}

function DataStatus({ status }) {
  const news = status.news || {};
  const gate = status.sentiment || {};
  const keys = status.keys || {};
  return (
    <div className="card">
      <h3>Status data dan layanan</h3>
      <Table caption="Status data per liga" rows={status.leagues || []} rowKey={(l) => l.key} columns={[
        { label: 'Liga', get: (l) => l.name },
        { label: 'Riwayat laga', num: true, get: (l) => count(l.history && l.history.matches) },
        { label: 'Diperbarui', get: (l) => dateTime(l.history && l.history.updated_at) },
        { label: 'Sumber odds', get: (l) => (l.odds_source === 'manual' ? 'Manual' : 'The Odds API') },
        { label: 'Catatan', wrap: true, get: (l) => (l.history && l.history.note) || '–' },
      ]} />
      <ul className="plain">
        {Object.entries(keys).map(([name, present]) => (
          <li key={name}><code>{name}</code>: <span className={present ? 'pos' : 'muted'}>{present ? 'terpasang' : 'belum diisi'}</span></li>
        ))}
        <li>
          Agen berita: {!news.enabled ? 'dinonaktifkan' : news.available
            ? `siap (${news.provider} ${news.model || ''})`
            : `tidak tersedia. ${news.detail || ''}`}
        </li>
        <li>
          Validasi sentimen: {!gate.enabled ? 'dinonaktifkan' : gate.available
            ? `aktif (${gate.model}), menolak bila selisihnya ${dec1(gate.max_gap)} atau lebih`
            : 'tidak jalan karena PERPLEXITY_API_KEY belum diisi'}
        </li>
      </ul>
    </div>
  );
}

export default function Summary({ status, account, accountError, loadAccount, applyAccount, live }) {
  const sum = (account && account.summary) || {};
  const today = (account && account.today) || {};
  const risk = status.risk || {};
  const base = today.start_bankroll || 0;
  const pending = ((account && account.bets) || []).filter((b) => b.status === 'pending')
    .sort((a, b) => Date.parse(a.kickoff) - Date.parse(b.kickoff));
  const { model = {}, manual = {} } = sum.by_source || {};
  const vetoed = sum.vetoed || {};

  return (
    <>
      <div className="hero">
        <div>
          <h2>Ringkasan</h2>
          <p className="muted">Excel berisi taruhan yang sudah dicatat dan usulan 2 hari ke depan. Mengunduh tidak mencatat taruhan apa pun.</p>
          <NextRun automation={status.automation} />
        </div>
        <a className="button primary large" href="/api/picks.xlsx?days=2" download>Unduh Excel daftar taruhan</a>
      </div>

      {accountError && <ErrorBox error={accountError} retry={loadAccount} />}
      {!account && !accountError && <Loading>Memuat akun…</Loading>}

      {account && (
        <>
          <div className="tiles">
            <Tile label="Bankroll virtual" value={money(account.bankroll)} sub={`Modal awal ${money(account.initial_bankroll)}`} />
            <Tile label="ROI" value={signedPct(sum.roi)} sub={`Laba/rugi ${signedMoney(sum.profit)}`} cls={tone(sum.roi)} />
            <Tile label="CLV rata-rata" value={signedPct(sum.clv_mean)} cls={tone(sum.clv_mean)} />
            <Tile label="Hit rate" value={pct(sum.hit_rate)} sub={`${count(sum.wins)} menang, ${count(sum.losses)} kalah`} />
            <Tile label="Eksposur terbuka" value={money(account.open_exposure)} sub={`${count(sum.pending)} taruhan menunggu`} />
          </div>

          <div className="chart-grid">
            <div className="card">
              <h3>Bankroll dari taruhan selesai</h3>
              <BankrollCurve account={account} />
              <p className="muted"><a href="#analytics">Riwayat lengkap di Analytics</a></p>
            </div>
            <div className="card">
              <h3>Batas risiko hari ini</h3>
              <Meter label="Eksposur harian" used={today.exposure} limit={base * risk.max_daily_exposure_pct}
                limitPct={risk.max_daily_exposure_pct} note="" />
              <Meter label="Stop-loss harian" used={Math.max(0, -(today.realized_pnl || 0))} limit={base * risk.daily_stop_loss_pct}
                limitPct={risk.daily_stop_loss_pct}
                note={today.stop_loss_active ? 'Stop-loss aktif: taruhan baru hari ini ditahan.' : 'Stop-loss tidak aktif.'} />
            </div>
          </div>

          <div className="card">
            <h3>Taruhan menunggu hasil</h3>
            {pending.length ? (
              <ul className="picks bets">
                {pending.map((b) => (
                  <li key={b.id}>
                    <div className="bet-meta">{b.league} · {dateTime(b.kickoff)}</div>
                    <Fixture bet={b} live={live.bets[b.id]} />
                    <div className="bet-foot">
                      <div>
                        <strong>Pilih: {pickName(b)}</strong>{b.source === 'manual' && <small className="tag">manual</small>}
                        <IfNow live={live.bets[b.id]} />
                      </div>
                      <div className="amount">
                        <strong>{money(b.stake)}</strong>
                        <div className="muted">odds {odd(b.odds)}</div>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            ) : <Empty>Tidak ada taruhan menunggu. Buat dari halaman <a href="#laga">Laga Mendatang</a>.</Empty>}
            {pending.length > 0 && <LiveNote live={live} />}
            <ScoreActions applyAccount={applyAccount} loadAccount={loadAccount} />
          </div>

          {(manual.n_bets > 0 || vetoed.n_bets > 0) && (
            <div className="card">
              <h3>Kinerja menurut asalnya</h3>
              <p className="muted">
                Dipisah supaya taruhan pilihan Anda sendiri tidak mengubah penilaian terhadap model.
                {vetoed.n_bets > 0 && ' "Ditolak sentimen" menghitung hasil andai taruhannya tetap dipasang dengan jumlah sama rata: bila ROI-nya negatif, penolakannya tepat.'}
              </p>
              <Table caption="Kinerja menurut asal taruhan" rowKey={([name]) => name} rows={[
                ['Model', model],
                ...(manual.n_bets > 0 ? [['Manual', manual]] : []),
                ...(vetoed.n_bets > 0 ? [['Ditolak sentimen', vetoed]] : []),
              ]} columns={[
                { label: 'Asal', get: ([name]) => name },
                { label: 'Taruhan', num: true, get: ([, s]) => count(s.n_bets) },
                { label: 'Menunggu', num: true, get: ([, s]) => count(s.pending) },
                { label: 'Menang / kalah', num: true, get: ([, s]) => `${count(s.wins)} / ${count(s.losses)}` },
                { label: 'Laba/rugi', num: true, get: ([, s]) => signedMoney(s.profit), tone: ([, s]) => tone(s.profit) },
                { label: 'ROI', num: true, get: ([, s]) => signedPct(s.roi), tone: ([, s]) => tone(s.roi) },
                { label: 'CLV', num: true, get: ([, s]) => signedPct(s.clv_mean), tone: ([, s]) => tone(s.clv_mean) },
              ]} />
              <p className="muted"><a href="#analytics">Lihat riwayat taruhan, hasil per hari, dan penjelasan CLV di Analytics</a></p>
            </div>
          )}
        </>
      )}
      <DataStatus status={status} />
    </>
  );
}
