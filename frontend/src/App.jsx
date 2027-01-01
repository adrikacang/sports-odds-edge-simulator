import { useCallback, useEffect, useRef, useState } from 'react';
import { api, setTimeZone } from './lib.js';
import { ErrorBox, Loading } from './ui.jsx';
import Summary from './pages/Summary.jsx';
import Backtest from './pages/Backtest.jsx';
import Matches from './pages/Matches.jsx';
import Scores from './pages/Scores.jsx';
import Risk from './pages/Risk.jsx';

const TABS = [
  ['ringkasan', 'Ringkasan', Summary],
  ['simulasi', 'Simulasi', Backtest],
  ['laga', 'Laga Mendatang', Matches],
  ['skor', 'Cek Skor', Scores],
  ['risiko', 'Risiko', Risk],
];

const readHash = () => {
  const name = window.location.hash.slice(1);
  return TABS.some(([key]) => key === name) ? name : 'ringkasan';
};

export default function App() {
  const [tab, setTab] = useState(readHash);
  const [visited, setVisited] = useState(() => new Set([readHash()]));
  const [status, setStatus] = useState(null);
  const [statusError, setStatusError] = useState(null);
  const [account, setAccount] = useState(null);
  const [accountError, setAccountError] = useState(null);
  const [resetVersion, setResetVersion] = useState(0);
  const accountSeq = useRef(0);
  const main = useRef(null);

  const loadStatus = useCallback(async () => {
    setStatusError(null);
    try {
      const data = await api('/api/status');
      setTimeZone(data.timezone);
      setStatus(data);
    } catch (error) {
      setStatusError(error);
    }
  }, []);

  const loadAccount = useCallback(async () => {
    const seq = ++accountSeq.current;
    setAccountError(null);
    try {
      const data = await api('/api/account');
      if (seq === accountSeq.current) setAccount(data);
    } catch (error) {
      if (seq === accountSeq.current) setAccountError(error);
    }
  }, []);

  const applyAccount = useCallback((data) => {
    if (!data || !data.summary) { loadAccount(); return; }
    accountSeq.current += 1;
    setAccountError(null);
    setAccount(data);
  }, [loadAccount]);

  useEffect(() => { loadStatus(); }, [loadStatus]);
  useEffect(() => {
    if (tab === 'ringkasan' || tab === 'skor') loadAccount();
  }, [tab, loadAccount]);
  useEffect(() => {
    const onHash = () => {
      const next = readHash();
      setTab(next);
      setVisited((old) => new Set(old).add(next));
    };
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const shared = {
    status, setStatus, account, accountError, loadAccount, applyAccount, resetVersion,
    onReset: (data) => { applyAccount(data); setResetVersion((v) => v + 1); },
  };

  return (
    <>
      <button type="button" className="skip" onClick={() => main.current.focus()}>Lompat ke konten</button>
      <p className="mode-banner"><strong>MODE SIMULASI:</strong> modal virtual, tidak ada taruhan yang dipasang ke bandar mana pun. Pada uji data nyata model bawaan rugi di semua liga yang diuji: EPL −14,6%, Championship −9,3%, La Liga −28,3%, NBA −6,7%.</p>
      <header className="top">
        <h1>Sports Odds Edge Simulator</h1>
        <nav aria-label="Halaman">
          {TABS.map(([key, label]) => (
            <a key={key} href={`#${key}`} aria-current={tab === key ? 'page' : undefined}>{label}</a>
          ))}
        </nav>
      </header>
      <main ref={main} tabIndex={-1}>
        <details className="help">
          <summary>Apa itu edge, CLV, dan skor Brier?</summary>
          <dl>
            <dt>Edge</dt>
            <dd>Perkiraan keuntungan per rupiah menurut model: peluang model × odds − 1. Edge positif belum tentu benar, karena model bisa keliru.</dd>
            <dt>CLV (closing line value)</dt>
            <dd>Perbandingan odds yang diambil dengan odds penutupan (sesaat sebelum laga). CLV positif secara konsisten menandakan keputusan lebih baik daripada pasar.</dd>
            <dt>Skor Brier</dt>
            <dd>Ukuran kesalahan peluang prediksi. Makin kecil makin baik. Bandingkan model dengan odds penutupan.</dd>
          </dl>
        </details>
        {statusError && <ErrorBox error={statusError} retry={loadStatus} />}
        {!status && !statusError && <Loading>Memuat status aplikasi…</Loading>}
        {/* Halaman yang sudah dibuka tetap terpasang agar isian dan hasil tidak hilang. */}
        {status && TABS.filter(([key]) => visited.has(key)).map(([key, label, Page]) => (
          <section key={key} hidden={tab !== key} aria-label={label}>
            <Page {...shared} active={tab === key} />
          </section>
        ))}
      </main>
    </>
  );
}
