/* Hitung mundur kickoff dan skor langsung untuk taruhan yang sudah dipasang. */
import { useEffect, useState } from 'react';
import { api, formatTime, isNum, signedMoney } from './lib.js';
import { Countdown, List, useNow } from './ui.jsx';

const WINDOW = 4 * 60 * 60 * 1000; // sama dengan di server: sesudah ini skor langsung tidak dicari lagi
const RETRY = 60 * 1000;

const running = (bet, now) => {
  const age = now - Date.parse(bet.kickoff);
  return bet.status === 'pending' && age >= 0 && age <= WINDOW;
};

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
          setLive({
            bets: Object.fromEntries(data.bets.map((row) => [row.bet_id, row])),
            at: data.bets.map((row) => row.as_of).filter(Boolean).sort().pop() || null, errors: data.errors,
          });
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

/* Hanya posisi permainan: menit untuk sepak bola, Q1–Q4 untuk basket. Tanpa sisa waktu. */
function position(sport, { phase, minute, minute_official: official, period }) {
  if (phase === 'half_time') return 'HT';
  if (sport === 'basketball') return period > 4 ? `OT${period > 5 ? period - 4 : ''}` : period ? `Q${period}` : '';
  if (phase === 'extra_time') return 'ET';
  if (!minute) return '';
  return minute >= 90 ? "90+'" : `${official ? '' : '±'}${minute}'`;
}

const IDLE = {
  scheduled: 'jamnya sudah lewat, kickoff belum tercatat',
  stopped: 'dihentikan atau ditunda',
  ended: 'seharusnya sudah selesai, tekan "Cek skor sekarang"',
};

/* Papan skor: tuan rumah, skor, tamu; di bawahnya hitung mundur ke kickoff atau penanda langsung. */
export function Fixture({ bet, live }) {
  const started = useNow() >= Date.parse(bet.kickoff);
  const now = started ? live : null;
  const scored = now && isNum(now.home_score) && isNum(now.away_score);
  let status;
  if (!started) status = <>mulai dalam <Countdown to={bet.kickoff} /></>;
  else if (!now) status = 'sudah mulai, skor sedang diambil…';
  else if (now.phase === 'finished') status = <span className="done-pill">Selesai</span>;
  else if (IDLE[now.phase]) status = IDLE[now.phase];
  else if (!now.source) status = 'skor langsung belum tersedia';
  else {
    const at = position(bet.sport, now);
    status = <span className="live-pill"><span className="live-dot" aria-hidden="true" />LIVE{at && <b>{at}</b>}</span>;
  }
  return (
    <div className="fixture">
      <div className="teams">
        <span className="team home">{bet.home}</span>
        {scored
          ? <span className="score" role="img" aria-label={`Skor ${now.home_score} lawan ${now.away_score}`}><b>{now.home_score}</b><b>{now.away_score}</b></span>
          : <span className="versus">vs</span>}
        <span className="team away">{bet.away}</span>
      </div>
      <span className="fixture-time">{status}</span>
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
