import { useCallback, useEffect, useRef, useState } from 'react';
import { SEL, STATUS, api, count, dateTime, dec1, isNum, money, odd, pct, signedPct } from '../lib.js';
import { Empty, ErrorBox, List, Loading, Notice, Table, TaskStatus, useTask } from '../ui.jsx';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function Source({ source, index }) {
  let url = null;
  try { url = new URL(source); } catch { /* bukan URL */ }
  if (!url || !['http:', 'https:'].includes(url.protocol)) return <span>{String(source)}</span>;
  return <a href={url.href} target="_blank" rel="noopener noreferrer">{url.hostname} [{index + 1}]</a>;
}

function News({ match }) {
  const items = match.news || [];
  return (
    <div className="news">
      <h4>Berita{isNum(match.news_shift) ? ` · pergeseran peluang ${signedPct(match.news_shift)}` : ''}</h4>
      {!items.length ? <p className="muted">Belum ada sinyal berita.</p> : (
        <ul>
          {items.map((n, i) => (
            <li key={i}>
              <strong>{n.team}</strong>: {(n.absent_players || []).length ? `absen ${n.absent_players.join(', ')}` : 'tidak ada pemain absen tercatat'}
              {` · dampak ${dec1(n.impact)} · keyakinan ${pct(n.confidence)}`}
              {n.as_of ? ` · per ${dateTime(n.as_of)}` : ''}
              {(n.sources || []).length > 0 && (
                <div>Sumber: {n.sources.map((src, j) => <span key={j}>{j ? ', ' : ''}<Source source={src} index={j} /></span>)}</div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function MatchCard({ match, draft, onDraft, onSaved, selected, onSelect }) {
  const task = useTask();
  const [invalid, setInvalid] = useState([]);
  const keys = match.sport === 'soccer' ? ['home', 'draw', 'away'] : ['home', 'away'];
  const probs = match.probabilities || {};
  const names = { home: match.home, draw: 'Seri', away: match.away };
  const title = `${match.home} vs ${match.away}`;
  const value = (key) => draft[key] ?? (match.odds && isNum(match.odds[key]) ? String(match.odds[key]) : '');
  const ev = match.evaluation;

  const save = (event) => {
    event.preventDefault();
    const body = { match_id: match.match_id, kind: 'decision' };
    const bad = [];
    for (const key of keys) {
      body[key] = Number(value(key));
      if (!(Number.isFinite(body[key]) && body[key] > 1)) bad.push(key);
    }
    setInvalid(bad);
    if (bad.length) { task.fail('Isi semua odds desimal dengan angka lebih besar dari 1.'); return; }
    task.run('Menyimpan odds…', async () => {
      const data = await api('/api/odds', body);
      onSaved(data.match);
    });
  };

  return (
    <article className="card match">
      <div className="match-head">
        <div>
          <h3>{title}</h3>
          <div className="muted">{dateTime(match.kickoff)} · keyakinan {pct(match.confidence)}</div>
        </div>
        {match.bet ? (
          <span className="badge">
            Sudah dipasang: {names[match.bet.selection] || match.bet.selection} @ {odd(match.bet.odds)}, {money(match.bet.stake)} ({STATUS[match.bet.status] || match.bet.status})
          </span>
        ) : (
          <label className="check">
            <input type="checkbox" checked={selected} disabled={!match.odds} aria-label={`Pilih ${title}`}
              onChange={(e) => onSelect(match.match_id, e.target.checked)} />
            Pilih
          </label>
        )}
      </div>
      {!probs.model && <p className="muted">Peluang model belum ada: riwayat belum dimuat atau tim tidak dikenal.</p>}
      <form noValidate onSubmit={save}>
        <table>
          <thead>
            <tr><th scope="col">Hasil</th><th scope="col" className="num">Model</th><th scope="col" className="num">Pasar</th><th scope="col">Odds</th></tr>
          </thead>
          <tbody>
            {keys.map((key) => (
              <tr key={key}>
                <th scope="row">{names[key]}</th>
                <td className="num">{pct(probs.model && probs.model[key])}</td>
                <td className="num">{pct(probs.market && probs.market[key])}</td>
                <td>
                  <input type="number" step="0.01" min="1.01" inputMode="decimal" value={value(key)}
                    aria-invalid={invalid.includes(key)} aria-label={`Odds desimal ${SEL[key]} untuk ${title}`}
                    onChange={(e) => onDraft(match.match_id, key, e.target.value)} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="actions">
          <button type="submit" disabled={task.busy}>Simpan odds</button>
          <span className="muted">
            {match.odds
              ? `Odds ${match.odds.source === 'manual' ? 'manual' : match.odds.source || ''} · ${dateTime(match.odds.captured_at)}`
              : 'Belum ada odds. Isi odds desimal (lebih besar dari 1).'}
          </span>
        </div>
      </form>
      <TaskStatus task={task} />
      {ev ? (
        <Notice level={ev.action === 'bet' ? 'good' : 'warning'}>
          <p><strong>{ev.action === 'bet' ? 'Layak dipasang (virtual)' : 'Lewati'}</strong> · {names[ev.selection] || ev.selection || '–'} @ {odd(ev.odds)} · edge {signedPct(ev.edge)} · stake {money(ev.stake)}</p>
          <p>Alasan: {ev.alasan || '–'}</p>
        </Notice>
      ) : <p className="muted">Evaluasi muncul setelah odds tersedia.</p>}
      <News match={match} />
    </article>
  );
}

export default function Matches({ status, setStatus, applyAccount, active, resetVersion }) {
  const leagues = status.leagues || [];
  const [league, setLeague] = useState(leagues[0] ? leagues[0].key : '');
  const [list, setList] = useState({ league: '', data: null, error: null, loading: false });
  const [selected, setSelected] = useState(() => new Set());
  const [drafts, setDrafts] = useState({});
  const [message, setMessage] = useState(null);
  const [decisions, setDecisions] = useState(null);
  const task = useTask();
  const seq = useRef(0);
  const current = useRef(league);
  current.current = league;

  const load = useCallback(async () => {
    const key = current.current;
    if (!key) return;
    const ticket = ++seq.current;
    setList((old) => ({ league: key, data: old.league === key ? old.data : null, error: null, loading: true }));
    try {
      const data = await api(`/api/matches?league=${encodeURIComponent(key)}&days=7`);
      if (ticket !== seq.current) return;
      setList({ league: key, data, error: null, loading: false });
      const usable = new Set((data.matches || []).filter((m) => !m.bet && m.odds).map((m) => m.match_id));
      setSelected((old) => new Set([...old].filter((id) => usable.has(id))));
    } catch (error) {
      if (ticket === seq.current) setList({ league: key, data: null, error, loading: false });
    }
  }, []);

  useEffect(() => { if (active) load(); }, [active, league, resetVersion, load]);
  useEffect(() => { setDecisions(null); }, [resetVersion]);

  const ready = list.league === league;
  const data = ready ? list.data : null;
  const matches = (data && data.matches) || [];
  const info = leagues.find((l) => l.key === league);
  const history = (info && info.history) || {};
  const news = status.news || {};

  const changeLeague = (key) => {
    setLeague(key);
    setSelected(new Set());
    setMessage(null);
    setDecisions(null);
    task.clear();
  };

  const loadData = () => task.run(`Memuat data ${league} di latar belakang…`, async () => {
    const key = league;
    setMessage(null);
    await api('/api/data/refresh', { league: key });
    let state = null;
    for (let i = 0; i < 300; i++) {
      await sleep(2000);
      const res = await api('/api/data/status');
      state = res.leagues && res.leagues[key];
      if (!state || state.state !== 'running') break;
    }
    if (state && state.state === 'running') throw new Error('Pemuatan data belum selesai. Coba segarkan daftar nanti.');
    if (state && state.state === 'error') throw new Error(state.message || `Gagal memuat data ${key}.`);
    try { setStatus(await api('/api/status')); } catch { /* daftar laga tetap dimuat */ }
    if (current.current !== key) return;
    await load();
    setMessage(<Notice level="good">Data {key} selesai dimuat{state ? ` (${count(state.matches)} laga)` : ''}. {state && state.message}</Notice>);
  });

  const searchNews = () => {
    const ids = selected.size ? [...selected] : matches.map((m) => m.match_id);
    task.run(`Mencari berita untuk ${ids.length} laga…`, async () => {
      setMessage(null);
      const res = await api('/api/news/refresh', { match_ids: ids });
      await load();
      const errors = res.errors || [];
      const notes = res.notes || [];
      setMessage(
        <Notice level={errors.length ? 'warning' : 'good'}>
          <p>Berita selesai: {count(res.signals)} sinyal, {count(res.llm_calls)} panggilan model, ±{count(res.tokens_estimated)} token, {count(res.skipped_low_edge)} laga dilewati filter hemat token.</p>
          {errors.length > 0 && <List items={errors} />}
          {notes.length > 0 && <><h4>Dilewati filter hemat token</h4><List items={notes} /></>}
        </Notice>,
      );
    });
  };

  const place = () => task.run('Menjalankan aturan keputusan…', async () => {
    setMessage(null);
    setDecisions(null);
    const res = await api('/api/bets', { match_ids: [...selected] });
    setSelected(new Set());
    setDecisions(res.decisions || []);
    applyAccount(res.account);
    await load();
  });

  return (
    <>
      <h2>Laga mendatang (paper trading)</h2>
      {!leagues.length ? <Empty>Belum ada liga yang tersedia.</Empty> : (
        <div className="card">
          <div className="toolbar">
            <label>Liga
              <select value={league} onChange={(e) => changeLeague(e.target.value)} disabled={task.busy}>
                {leagues.map((l) => <option key={l.key} value={l.key}>{l.name} ({l.key})</option>)}
              </select>
            </label>
            <button type="button" onClick={loadData} disabled={task.busy}>Muat data liga</button>
            <button type="button" onClick={searchNews} disabled={task.busy || !matches.length || news.enabled === false}>Cari berita</button>
            <button type="button" onClick={() => { setMessage(null); task.clear(); load(); }} disabled={task.busy}>Segarkan daftar</button>
          </div>
          <p className="muted">
            Riwayat: {count(history.matches)} laga{history.updated_at ? `, diperbarui ${dateTime(history.updated_at)}` : ''}. {history.note}{' '}
            {info && (info.odds_source === 'manual' ? 'Odds diisi manual.' : 'Odds dari The Odds API, bisa diisi manual.')}{' '}
            {news.enabled === false ? 'Agen berita dinonaktifkan.' : !news.available ? `Model berita tidak tersedia: ${news.detail || 'tidak diketahui'}.` : ''}
          </p>
        </div>
      )}
      <TaskStatus task={task} />
      <div aria-live="polite">{message}</div>
      {decisions && (
        <div className="card" aria-live="polite">
          <h3>Keputusan taruhan virtual</h3>
          {decisions.length ? (
            <Table caption="Keputusan taruhan virtual" rows={decisions} columns={[
              { label: 'Laga', get: (d) => `${d.home_team} vs ${d.away_team}` },
              { label: 'Keputusan', get: (d) => <span className={d.action === 'bet' ? 'badge' : 'muted'}>{d.action === 'bet' ? 'Dicatat' : 'Dilewati'}</span> },
              { label: 'Alasan', wrap: true, get: (d) => d.alasan || '–' },
              { label: 'Pilihan', get: (d) => SEL[d.selection] || d.selection || '–' },
              { label: 'Odds', num: true, get: (d) => odd(d.odds) },
              { label: 'Edge', num: true, get: (d) => signedPct(d.edge) },
              { label: 'Stake', num: true, get: (d) => money(d.stake) },
            ]} />
          ) : <Empty>Tidak ada keputusan.</Empty>}
        </div>
      )}
      {ready && list.error && <ErrorBox error={list.error} retry={load} />}
      {ready && list.loading && !data && <Loading>Memuat laga…</Loading>}
      {data && (
        <>
          {data.note && <Notice level="warning">{data.note}</Notice>}
          {!matches.length && <Empty>Tidak ada laga dalam 7 hari ke depan. Coba "Muat data liga".</Empty>}
          {matches.map((match) => (
            <MatchCard key={match.match_id} match={match} draft={drafts[match.match_id] || {}}
              selected={selected.has(match.match_id)}
              onSelect={(id, on) => setSelected((old) => {
                const next = new Set(old);
                if (on) next.add(id); else next.delete(id);
                return next;
              })}
              onDraft={(id, key, v) => setDrafts((old) => ({ ...old, [id]: { ...old[id], [key]: v } }))}
              onSaved={(updated) => {
                setDrafts((old) => ({ ...old, [updated.match_id]: {} }));
                setList((old) => (old.data ? {
                  ...old,
                  data: { ...old.data, matches: old.data.matches.map((m) => (m.match_id === updated.match_id ? updated : m)) },
                } : old));
              }} />
          ))}
          <p className="muted">Daftar dibuat {dateTime(data.generated_at)}.</p>
        </>
      )}
      {matches.some((m) => !m.bet) && (
        <div className="placebar">
          <span>{selected.size} laga dipilih</span>
          <button type="button" className="primary" onClick={place} disabled={task.busy || !selected.size}>Pasang taruhan virtual</button>
        </div>
      )}
    </>
  );
}
