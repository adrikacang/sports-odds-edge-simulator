import { useCallback, useEffect, useRef, useState } from 'react';
import { SEL, STATUS, api, count, dateTime, dec1, isNum, loadingDataText, money, odd, pct, signedPct, waitForLeagueData } from '../lib.js';
import { Countdown, Empty, ErrorBox, List, Loading, Notice, TaskStatus, useTask } from '../ui.jsx';

/* Evaluasi model bila laga ini layak dipasang menurut aturan, selain itu null. */
const suggestion = (match) => (match.evaluation && match.evaluation.action === 'bet' ? match.evaluation : null);

/* Jumlah dan asal satu pilihan. Selama jumlahnya tidak diubah, saran model dipakai apa adanya. */
function readPick(match, pick, risk) {
  const idea = suggestion(match);
  const same = !!idea && idea.selection === pick.selection;
  const stake = pick.stake ?? String(same ? idea.stake : risk.min_stake || '');
  return { stake, followsModel: same && Number(stake) === idea.stake };
}

function Source({ source, index }) {
  let url = null;
  try { url = new URL(source); } catch { /* bukan URL */ }
  if (!url || !['http:', 'https:'].includes(url.protocol)) return <span>{String(source)}</span>;
  return <a href={url.href} target="_blank" rel="noopener noreferrer">{url.hostname} [{index + 1}]</a>;
}

const Sources = ({ items }) => (items || []).length > 0 && (
  <div>Sumber: {items.map((src, i) => <span key={i}>{i ? ', ' : ''}<Source source={src} index={i} /></span>)}</div>
);

/* Validasi terakhir sebelum taruhan model dicatat. Nilainya dibanding kondisi tim itu sendiri biasanya. */
function Sentiment({ match }) {
  const mood = match.sentiment;
  if (!mood) return null;
  const score = (v) => `${v > 0 ? '+' : ''}${dec1(v)}`;
  return (
    <div className="news">
      <h4>Sentimen berita · per {dateTime(mood.as_of)}</h4>
      {(mood.sources || []).length ? (
        <p>
          <strong>{match.home}</strong> {score(mood.home)}, <strong>{match.away}</strong> {score(mood.away)}{' '}
          <span className="muted">(-2 jauh lebih lemah dari biasanya, +2 jauh lebih kuat)</span>
        </p>
      ) : <p className="muted">Tidak ada berita untuk dinilai, jadi dianggap netral.</p>}
      <Sources items={mood.sources} />
    </div>
  );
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
              <Sources items={n.sources} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function MatchCard({ match, draft, onDraft, onSaved, pick, onPick, risk }) {
  const task = useTask();
  const [invalid, setInvalid] = useState([]);
  const keys = match.sport === 'soccer' ? ['home', 'draw', 'away'] : ['home', 'away'];
  const probs = match.probabilities || {};
  const names = { home: match.home, draw: 'Seri', away: match.away };
  const title = `${match.home} vs ${match.away}`;
  const value = (key) => draft[key] ?? (match.odds && isNum(match.odds[key]) ? String(match.odds[key]) : '');
  const ev = match.evaluation;
  const idea = suggestion(match);
  const edges = (ev && ev.edges) || {};
  const edited = !match.odds || keys.some((key) => draft[key] !== undefined && Number(draft[key]) !== match.odds[key]);
  const chosen = pick && match.odds ? readPick(match, pick, risk) : null;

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
          <div className="muted">{dateTime(match.kickoff)} · <Countdown to={match.kickoff} before="mulai dalam ">sudah mulai, tidak bisa dipasang lagi</Countdown> · keyakinan {pct(match.confidence)}</div>
        </div>
        {match.bet && (
          <span className="badge">
            Sudah dipasang{match.bet.source === 'manual' ? ' manual' : ''}: {names[match.bet.selection] || match.bet.selection} @ {odd(match.bet.odds)}, {money(match.bet.stake)} ({STATUS[match.bet.status] || match.bet.status})
          </span>
        )}
      </div>
      {!probs.model && <p className="muted">Peluang model belum ada: riwayat belum dimuat atau tim tidak dikenal.</p>}
      <form noValidate onSubmit={save}>
        <table>
          <thead>
            <tr>
              <th scope="col">{match.bet ? 'Hasil' : 'Pilih hasil'}</th>
              <th scope="col" className="num">Model</th><th scope="col" className="num">Pasar</th><th scope="col" className="num">Edge</th><th scope="col">Odds</th>
            </tr>
          </thead>
          <tbody>
            {keys.map((key) => (
              <tr key={key} className={chosen && pick.selection === key ? 'picked' : undefined}>
                <th scope="row">
                  {match.bet ? names[key] : (
                    <label className="check">
                      <input type="checkbox" checked={!!chosen && pick.selection === key} disabled={edited}
                        aria-label={`Pilih ${key === 'draw' ? 'seri' : names[key]} di ${title}`}
                        onChange={(e) => onPick(match.match_id, e.target.checked ? { selection: key } : null)} />
                      <span>{names[key]}{idea && idea.selection === key && <small className="tag">saran model</small>}</span>
                    </label>
                  )}
                </th>
                <td className="num">{pct(probs.model && probs.model[key])}</td>
                <td className="num">{pct(probs.market && probs.market[key])}</td>
                <td className="num">{signedPct(edges[key])}</td>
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
          <button type="submit" disabled={task.busy || !edited}>Simpan odds</button>
          <span className="muted">
            {!match.odds ? 'Belum ada odds. Isi odds desimal (lebih besar dari 1), lalu simpan.'
              : edited ? 'Odds diubah. Simpan dulu sebelum memilih hasil.'
                : `Odds ${match.odds.source === 'manual' ? 'manual' : match.odds.source || ''} · ${dateTime(match.odds.captured_at)}. Tidak perlu disimpan bila tidak diubah.`}
          </span>
        </div>
      </form>
      <TaskStatus task={task} />
      {chosen && (
        <div className="pickline">
          <label>Jumlah virtual (Rp)
            <input type="number" min={risk.min_stake} step={risk.stake_rounding} inputMode="numeric" value={chosen.stake}
              onChange={(e) => onPick(match.match_id, { ...pick, stake: e.target.value })} />
          </label>
          <p>
            <strong>{names[pick.selection]} @ {odd(match.odds[pick.selection])}</strong>, untung {money(Number(chosen.stake) * (match.odds[pick.selection] - 1))} bila benar.{' '}
            <span className="muted">{chosen.followsModel ? 'Sesuai saran model.'
              : `Pilihan manual${isNum(edges[pick.selection]) ? `, edge menurut model ${signedPct(edges[pick.selection])}` : ''}.`}</span>
          </p>
        </div>
      )}
      {!match.bet && (ev ? (
        <Notice level={idea ? 'good' : 'warning'}>
          <p><strong>{idea ? 'Saran model: pasang' : 'Saran model: lewati'}</strong> · {names[ev.selection] || ev.selection || '–'} @ {odd(ev.odds)} · edge {signedPct(ev.edge)}{idea ? ` · ${money(ev.stake)}` : ''}</p>
          <p>Alasan: {ev.alasan || '–'}{idea ? '' : '. Anda tetap bisa memasangnya dengan mencentang hasil di tabel.'}</p>
        </Notice>
      ) : <p className="muted">Evaluasi muncul setelah odds tersedia.</p>)}
      <News match={match} />
      <Sentiment match={match} />
    </article>
  );
}

/* Hasil pemasangan, tampil di bilah bawah tempat tombolnya diklik. */
function PlaceResult({ decisions, errors }) {
  const placed = decisions.filter((d) => d.action === 'bet');
  const refused = decisions.filter((d) => d.action !== 'bet');
  return (
    <>
      {placed.length > 0 && (
        <p><strong className="pos">{placed.length} taruhan virtual dicatat</strong>, total {money(placed.reduce((sum, d) => sum + d.stake, 0))}. <a href="#ringkasan">Lihat di Ringkasan</a></p>
      )}
      {refused.length > 0 && (
        <>
          <p><strong className="neg">{refused.length} tidak dicatat:</strong></p>
          <List items={refused.map((d) => `${d.home_team} vs ${d.away_team}: ${d.alasan}`)} />
        </>
      )}
      {errors.length > 0 && <List items={errors} />}
    </>
  );
}

export default function Matches({ status, setStatus, account, applyAccount, active, resetVersion }) {
  const leagues = status.leagues || [];
  const risk = status.risk || {};
  const [league, setLeague] = useState(leagues[0] ? leagues[0].key : '');
  const [list, setList] = useState({ league: '', data: null, error: null, loading: false });
  const [picks, setPicks] = useState({});
  const [drafts, setDrafts] = useState({});
  const [message, setMessage] = useState(null);
  const [decisions, setDecisions] = useState(null);
  const [placeErrors, setPlaceErrors] = useState([]);
  const task = useTask();
  const placing = useTask();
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
      setPicks((old) => Object.fromEntries(Object.entries(old).filter(([id]) => usable.has(id))));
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
  const gate = status.sentiment || {};
  const busy = task.busy || placing.busy;
  const chosen = matches.filter((m) => picks[m.match_id] && m.odds && !m.bet)
    .map((match) => ({ match, ...picks[match.match_id], ...readPick(match, picks[match.match_id], risk) }));
  const ideas = matches.filter((m) => !m.bet && suggestion(m));
  const today = account && account.today;
  const room = today ? Math.max(0, today.start_bankroll * risk.max_daily_exposure_pct - today.exposure) : null;

  const changeLeague = (key) => {
    setLeague(key);
    setPicks({});
    setMessage(null);
    setDecisions(null);
    task.clear();
    placing.clear();
  };

  const pickOne = (id, pick) => {
    setDecisions(null);
    placing.clear();
    setPicks((old) => {
      const { [id]: _, ...rest } = old;
      return pick ? { ...rest, [id]: pick } : rest;
    });
  };

  const pickIdeas = () => {
    setDecisions(null);
    placing.clear();
    setPicks((old) => ({ ...Object.fromEntries(ideas.map((m) => [m.match_id, { selection: suggestion(m).selection }])), ...old }));
  };

  const loadData = () => task.run(loadingDataText(league), async () => {
    const key = league;
    setMessage(null);
    await api('/api/data/refresh', { league: key });
    const state = await waitForLeagueData(key);
    try { setStatus(await api('/api/status')); } catch { /* daftar laga tetap dimuat */ }
    if (current.current !== key) return;
    await load();
    setMessage(<Notice level="good">Data {key} selesai dimuat{state ? ` (${count(state.matches)} laga)` : ''}. {state && state.message}</Notice>);
  });

  const searchNews = () => {
    const ids = (chosen.length ? chosen.map((c) => c.match) : matches).map((m) => m.match_id);
    task.run(`Mencari berita untuk ${ids.length} laga…`, async () => {
      setMessage(null);
      const res = await api('/api/news/refresh', { match_ids: ids });
      await load();
      const errors = res.errors || [];
      const notes = res.notes || [];
      setMessage(
        <Notice level={errors.length ? 'warning' : 'good'}>
          <p>Berita selesai: {count(res.signals)} sinyal, {count(res.searches)} pencarian, {count(res.llm_calls)} panggilan model, ±{count(res.tokens_estimated)} token, {count(res.sentiment_checks)} laga dicek sentimennya, {count(res.skipped_low_edge)} laga dilewati filter hemat token.</p>
          {errors.length > 0 && <List items={errors} />}
          {notes.length > 0 && <><h4>Dilewati filter hemat token</h4><List items={notes} /></>}
        </Notice>,
      );
    });
  };

  const place = () => {
    const empty = chosen.find((c) => !(Number(c.stake) > 0));
    setDecisions(null);
    if (empty) { placing.fail(`Isi jumlah untuk ${empty.match.home} vs ${empty.match.away}.`); return; }
    const label = chosen.some((c) => c.followsModel) && gate.enabled ? 'Mengecek berita, lalu mencatat taruhan virtual…' : 'Mencatat taruhan virtual…';
    placing.run(label, async () => {
      const res = await api('/api/bets', {
        match_ids: chosen.filter((c) => c.followsModel).map((c) => c.match.match_id),
        manual: chosen.filter((c) => !c.followsModel)
          .map((c) => ({ match_id: c.match.match_id, selection: c.selection, stake: Number(c.stake) })),
      });
      setDecisions(res.decisions || []);
      setPlaceErrors(res.errors || []);
      applyAccount(res.account);
      await load();  // pilihan yang tercatat ikut hilang; yang ditolak tetap bisa diperbaiki
    });
  };

  return (
    <>
      <h2>Laga mendatang (paper trading)</h2>
      {!leagues.length ? <Empty>Belum ada liga yang tersedia.</Empty> : (
        <div className="card">
          <div className="toolbar">
            <label>Liga
              <select value={league} onChange={(e) => changeLeague(e.target.value)} disabled={busy}>
                {leagues.map((l) => <option key={l.key} value={l.key}>{l.name} ({l.key})</option>)}
              </select>
            </label>
            <button type="button" onClick={loadData} disabled={busy}>Muat data liga</button>
            <button type="button" onClick={searchNews} disabled={busy || !matches.length || news.enabled === false}>Cari berita</button>
            <button type="button" onClick={() => { setMessage(null); task.clear(); load(); }} disabled={busy}>Segarkan daftar</button>
          </div>
          <p className="muted">
            Riwayat: {count(history.matches)} laga{history.updated_at ? `, diperbarui ${dateTime(history.updated_at)}` : ''}. {history.note}{' '}
            {info && (info.odds_source === 'manual' ? 'Odds diisi manual.' : 'Odds dari The Odds API, bisa diisi manual.')}{' '}
            {news.enabled === false ? 'Agen berita dinonaktifkan.' : !news.available ? `Model berita tidak tersedia: ${news.detail || 'tidak diketahui'}.` : ''}{' '}
            {gate.enabled && gate.available ? 'Sentimen berita dicek terakhir, saat saran model dipasang atau saat "Cari berita" ditekan. Pilihan manual tidak ikut disaring.' : ''}
          </p>
        </div>
      )}
      <TaskStatus task={task} />
      <div aria-live="polite">{message}</div>
      {ready && list.error && <ErrorBox error={list.error} retry={load} />}
      {ready && list.loading && !data && <Loading>Memuat laga…</Loading>}
      {data && (
        <>
          {data.note && <Notice level="warning">{data.note}</Notice>}
          {!matches.length && <Empty>Tidak ada laga dalam 7 hari ke depan. Coba "Muat data liga".</Empty>}
          {matches.map((match) => (
            <MatchCard key={match.match_id} match={match} draft={drafts[match.match_id] || {}}
              pick={picks[match.match_id]} onPick={pickOne} risk={risk}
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
      {(decisions || matches.some((m) => !m.bet)) && (
        <div className="placebar">
          <div className="placebar-text" aria-live="polite">
            {decisions ? <PlaceResult decisions={decisions} errors={placeErrors} /> : !placing.busy && !placing.error && (
              <p>
                {chosen.length ? `${chosen.length} laga dipilih, total ${money(chosen.reduce((sum, c) => sum + Number(c.stake), 0))}.` : 'Centang hasil di kartu laga untuk memilih.'}
                {isNum(room) && <span className="muted"> Sisa batas hari ini {money(room)}.</span>}
              </p>
            )}
            <TaskStatus task={placing} />
          </div>
          <div className="actions">
            {ideas.length > 0 && <button type="button" onClick={pickIdeas} disabled={busy}>Pilih saran model ({ideas.length})</button>}
            <button type="button" className="primary" onClick={place} disabled={busy || !chosen.length}>Pasang taruhan virtual</button>
          </div>
        </div>
      )}
    </>
  );
}
