import { useCallback, useEffect, useRef, useState } from 'react';
import { api, setTimeZone } from './lib.js';
import { useLive } from './live.jsx';
import { ErrorBox, Loading } from './ui.jsx';
import Summary from './pages/Summary.jsx';
import Analytics from './pages/Analytics.jsx';
import Backtest from './pages/Backtest.jsx';
import Matches from './pages/Matches.jsx';
import Scores from './pages/Scores.jsx';
import Champion from './pages/Champion.jsx';
import Risk from './pages/Risk.jsx';

const TABS = [
  ['ringkasan', 'Ringkasan', Summary],
  ['analytics', 'Analytics', Analytics],
  ['simulasi', 'Simulasi', Backtest],
  ['laga', 'Laga Mendatang', Matches],
  ['juara', 'Juara UCL', Champion],
  ['skor', 'Cek Skor', Scores],
  ['risiko', 'Risiko', Risk],
];

const ICONS = {
  mode: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 3v18M12 7h7.5M12 11h9M12 15h8.5M12 19h5.5',
  ringkasan: 'M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 13h7v7H4z',
  analytics: 'M4 20h16M7 20v-6M12 20V5M17 20v-10',
  simulasi: 'M4 4v16h16M7 15l4-5 3 3 5-7',
  laga: 'M4 6h16v14H4zM4 10h16M8 3v5M16 3v5',
  juara: 'M8 4h8v6a4 4 0 0 1-8 0zM8 6H5a3 4 0 0 0 3 5M16 6h3a3 4 0 0 1-3 5M12 14v5M8 20h8',
  skor: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM8 12l3 3 5-6',
  risiko: 'M12 3l8 3v6c0 5-3.5 7.5-8 9-4.5-1.5-8-4-8-9V6zM12 8v5M12 16.5v.01',
};

const Icon = ({ name }) => <svg className="icon" viewBox="0 0 24 24" aria-hidden="true"><path d={ICONS[name]} /></svg>;

function ThemeToggle() {
  const toggle = () => {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches;
    root.dataset.theme = dark ? 'light' : 'dark';
    try { localStorage.setItem('theme', root.dataset.theme); } catch { /* pilihan tidak tersimpan */ }
  };
  const label = 'Ganti mode terang atau malam';
  return <button type="button" className="theme-toggle" onClick={toggle} aria-label={label} title={label}><Icon name="mode" /></button>;
}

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
    if (tab === 'ringkasan' || tab === 'skor' || tab === 'laga') loadAccount();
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

  const live = useLive(account && account.bets, tab === 'ringkasan' || tab === 'skor');

  const shared = {
    status, setStatus, account, accountError, loadAccount, applyAccount, resetVersion, live,
    onReset: (data) => { applyAccount(data); setResetVersion((v) => v + 1); },
  };

  return (
    <>
      <button type="button" className="skip" onClick={() => main.current.focus()}>Lompat ke konten</button>
      <header className="appbar">
        <div className="appbar-inner">
          <div className="brand">
            <span className="brand-mark"><Icon name="simulasi" /></span>
            <div>
              <h1>Sports Odds Edge Simulator</h1>
              <p>Taruhan virtual untuk belajar peluang dan risiko</p>
            </div>
            <ThemeToggle />
          </div>
          <nav aria-label="Halaman">
            {TABS.map(([key, label]) => (
              <a key={key} href={`#${key}`} aria-current={tab === key ? 'page' : undefined}><Icon name={key} /><span>{label}</span></a>
            ))}
          </nav>
        </div>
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
