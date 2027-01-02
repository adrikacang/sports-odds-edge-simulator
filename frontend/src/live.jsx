/* Hitung mundur kickoff dan skor langsung untuk taruhan yang sudah dipasang. */
import { useEffect, useState } from 'react';
import { api, formatTime, isNum, signedMoney } from './lib.js';
import { Countdown, List, useNow } from './ui.jsx';

const WINDOW = 4 * 60 * 60 * 1000; // sama dengan di server: sesudah ini skor langsung tidak dicari lagi
const RETRY = 60 * 1000;
const JITTER = 90 * 1000;

const running = (bet, now) => {
  const age = now - Date.parse(bet.kickoff);
  return bet.status === 'pending' && age >= 0 && age <= WINDOW;
};

/* Perkiraan waktu selesai bergeser sedikit tiap diperbarui; geseran kecil diabaikan agar hitung mundurnya tidak meloncat. */
const steady = (old, row) => (old && old.phase === row.phase && Math.abs(Date.parse(old.ends_at) - Date.parse(row.ends_at)) < JITTER
  ? { ...row, ends_at: old.ends_at } : row);

/* Mengambil /api/live hanya selama ada laga yang berjalan dan halamannya terlihat. */
export function useLive(bets, active) {
  const [live, setLive] = useState({ bets: {}, at: null, errors: [] });
  useEffect(() => {
    if (!active || !bets) return undefined;
    let stopped = false;
    let busy = false;
    let next = 0;
    const tick = async () => {
      if (busy || document.hidden || Date.now() < next || !bets.some((b) => running(b, Date.now()))) return;
      busy = true;
      try {
        const data = await api('/api/live');
        next = Date.now() + data.refresh_seconds * 1000;
        if (!stopped) {
          setLive((old) => ({
            bets: Object.fromEntries(data.bets.map((row) => [row.bet_id, steady(old.bets[row.bet_id], row)])),
            at: data.bets.map((row) => row.as_of).filter(Boolean).sort().pop() || null, errors: data.errors,
          }));
        }
      } catch (error) {
        next = Date.now() + RETRY;
        if (!stopped) setLive((old) => ({ ...old, errors: [error.message] }));
      } finally {
        busy = false;
      }
    };
    tick();
    const timer = setInterval(tick, 1000);
    return () => { stopped = true; clearInterval(timer); };
  }, [bets, active]);
  return live;
}

const HALF = { first_half: 'babak 1', half_time: 'turun minum', second_half: 'babak 2', extra_time: 'perpanjangan waktu' };

function SoccerTime({ live: { phase, minute, minute_official: official, ends_at: endsAt } }) {
  const at = minute >= 90 ? ', menit 90+' : minute ? `, ${official ? '' : '± '}menit ${minute}` : '';
  return (
    <>
      {HALF[phase]}{at}
      {endsAt ? <> · sisa ± <Countdown to={endsAt} digital>0:00</Countdown></> : minute >= 90 && ' · tinggal waktu tambahan'}
    </>
  );
}

function BasketballTime({ live: { phase, period, clock, remaining_minutes: left } }) {
  const part = phase === 'half_time' ? 'turun minum' : period > 4 ? `overtime ${period - 4}` : period ? `kuarter ${period}` : 'sedang berjalan';
  return <>{part}{clock && `, ${clock}`}{isNum(left) && ` · sisa waktu main ${left} menit`}</>;
}

const IDLE = {
  scheduled: 'jamnya sudah lewat, kickoff belum tercatat',
  stopped: 'dihentikan atau ditunda',
  ended: 'seharusnya sudah selesai, tekan "Cek skor sekarang"',
};

/* "Tim A 1 – 2 Tim B" dengan hitung mundur di sampingnya: ke kickoff, atau ke akhir laga bila sedang berjalan. */
export function Fixture({ bet, live }) {
  const started = useNow() >= Date.parse(bet.kickoff);
  const now = started ? live : null;
  const scored = now && isNum(now.home_score) && isNum(now.away_score);
  let time;
  if (!started) time = <>mulai dalam <Countdown to={bet.kickoff} /></>;
  else if (!now) time = 'sudah mulai, skor sedang diambil…';
  else if (now.phase === 'finished') time = <span className="live-badge done">Selesai</span>;
  else if (IDLE[now.phase]) time = IDLE[now.phase];
  else if (!now.source) time = <>skor langsung belum tersedia{now.ends_at && <>, perkiraan sisa waktu <Countdown to={now.ends_at} digital>0:00</Countdown></>}</>;
  else time = <><span className="live-badge">Live</span> {bet.sport === 'basketball' ? <BasketballTime live={now} /> : <SoccerTime live={now} />}</>;
  return (
    <div className="fixture">
      <span>{bet.home} {scored ? <strong className="live-score">{now.home_score} – {now.away_score}</strong> : 'vs'} {bet.away}</span>
      <span className="fixture-time">{time}</span>
    </div>
  );
}

/* Nasib taruhan pada skor saat ini. */
export function IfNow({ live }) {
  if (!live || typeof live.winning !== 'boolean') return null;
  const done = live.phase === 'finished';
  return (
    <div className="muted">
      {done ? 'Hasilnya' : 'Bila berakhir sekarang'}: <strong className={live.winning ? 'pos' : 'neg'}>{live.winning ? 'menang' : 'kalah'} {signedMoney(live.pnl_if_now)}</strong>
      {done && '. Tekan "Cek skor sekarang" untuk mencatatnya.'}
    </div>
  );
}

/* Keterangan di bawah daftar, hanya setelah skor langsung pernah diambil. */
export function LiveNote({ live }) {
  if (!live.at && !live.errors.length) return null;
  return (
    <div className="muted">
      {live.at && <p>Skor langsung diperbarui tiap menit, terakhir {formatTime(live.at, { hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23' })} WIB. Sumbernya gratis dan bisa terlambat beberapa menit. Tanda ± berarti perkiraan.</p>}
      {live.errors.length > 0 && <List items={live.errors} />}
    </div>
  );
}
