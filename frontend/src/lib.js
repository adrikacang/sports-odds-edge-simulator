/* Format, API, dan CSV. */
export const SEL = { home: 'Tuan rumah', draw: 'Seri', away: 'Tandang' };
export const STATUS = { pending: 'Menunggu', won: 'Menang', lost: 'Kalah', void: 'Batal' };
export const SOURCE = { model: 'Model', manual: 'Manual' };
export const MODEL = { poisson: 'Poisson', elo: 'Elo', logistic: 'Regresi logistik' };

let timeZone = 'Asia/Jakarta';
export const setTimeZone = (zone) => { if (zone) timeZone = zone; };

export const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
const nf = (options) => new Intl.NumberFormat('id-ID', options);
const nfInt = nf({ maximumFractionDigits: 0 });
const nf1 = nf({ minimumFractionDigits: 1, maximumFractionDigits: 1 });
const nf2 = nf({ minimumFractionDigits: 2, maximumFractionDigits: 2 });
const nf4 = nf({ minimumFractionDigits: 4, maximumFractionDigits: 4 });
const nfCompact = nf({ notation: 'compact', maximumFractionDigits: 2 });

export const money = (v) => (isNum(v) ? `${v < 0 ? '−' : ''}Rp\u00A0${nfInt.format(Math.abs(v))}` : '–');
export const signedMoney = (v) => (isNum(v) && v > 0 ? `+${money(v)}` : money(v));
export const pct = (v) => (isNum(v) ? `${v < 0 ? '−' : ''}${nf1.format(Math.abs(v) * 100)}%` : '–');
export const signedPct = (v) => (isNum(v) && v > 0 ? `+${pct(v)}` : pct(v));
export const odd = (v) => (isNum(v) ? nf2.format(v) : '–');
export const dec1 = (v) => (isNum(v) ? nf1.format(v) : '–');
export const dec4 = (v) => (isNum(v) ? nf4.format(v) : '–');
export const count = (v) => (isNum(v) ? nfInt.format(v) : '–');
export const compact = (v) => nfCompact.format(v);
export const tone = (v) => (isNum(v) && v !== 0 ? (v > 0 ? 'pos' : 'neg') : '');

export function formatTime(value, options) {
  const date = new Date(value);
  if (value === null || value === undefined || value === '' || Number.isNaN(date.getTime())) return '–';
  return new Intl.DateTimeFormat('id-ID', { ...options, timeZone }).format(date);
}
export const dateTime = (v) => (v ? `${formatTime(v, { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })} WIB` : '–');
export const dateOnly = (v) => formatTime(v, { day: '2-digit', month: 'short', year: 'numeric' });

/* Nama tim yang dipilih, atau "Seri". */
export const pickName = (bet) => (bet.selection === 'home' ? bet.home : bet.selection === 'away' ? bet.away : SEL[bet.selection] || bet.selection || '–');

/* Kolom ekspor riwayat taruhan virtual. */
export const BET_CSV = ['id', 'match_id', 'decided_at', 'kickoff', 'league', 'sport', 'home', 'away', 'selection', 'odds', 'closing_odds', 'clv', 'p_model', 'edge', 'stake', 'status', 'score', 'pnl', 'alasan', 'source'];

const timeParts = (ms) => {
  const total = Math.ceil(ms / 1000);
  return [Math.floor(total / 86400), Math.floor(total / 3600) % 24, Math.floor(total / 60) % 60, total % 60];
};

/* "2 hari 3 jam" atau "1 jam 18 menit 5 detik". */
export function duration(ms) {
  const [d, h, m, s] = timeParts(ms);
  if (d) return `${d} hari ${h} jam`;
  return [h && `${h} jam`, (h || m) && `${m} menit`, `${s} detik`].filter(Boolean).join(' ');
}

/* "1:38:20" atau "14:05". */
export function clockTime(ms) {
  const [d, h, m, s] = timeParts(ms);
  const two = (v) => String(v).padStart(2, '0');
  return d || h ? `${d * 24 + h}:${two(m)}:${two(s)}` : `${m}:${two(s)}`;
}

export async function api(path, body) {
  const init = body === undefined
    ? { headers: { Accept: 'application/json' } }
    : { method: 'POST', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify(body) };
  let res;
  try {
    res = await fetch(path, init);
  } catch {
    throw new Error('Tidak dapat menghubungi server lokal. Pastikan aplikasi masih berjalan.');
  }
  let data = null;
  try { data = await res.json(); } catch { /* bukan JSON */ }
  if (!res.ok) {
    let detail = data && data.detail;
    if (Array.isArray(detail)) detail = detail.map((d) => d.msg || JSON.stringify(d)).join('; ');
    throw new Error(detail ? String(detail) : `Permintaan gagal (HTTP ${res.status}).`);
  }
  if (data === null) throw new Error('Respons server tidak dapat dibaca.');
  return data;
}

export function downloadCsv(filename, columns, rows) {
  const cell = (v) => {
    if (v === null || v === undefined) return '';
    let text = String(v);
    if (typeof v === 'string' && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
    return /[",\r\n;]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
  };
  const lines = [columns.join(','), ...rows.map((row) => columns.map((c) => cell(row[c])).join(','))];
  const url = URL.createObjectURL(new Blob(['\uFEFF' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' }));
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const chance = (v) => (!isNum(v) ? '-' : v === 0 ? '0%' : v < 0.001 ? '<0,1%' : pct(v));
export const fairOdds = (v) => (!isNum(v) ? '-' : v < 100 ? nf2.format(v) : nfInt.format(v));

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export async function leagueDataState(league) {
  const res = await api('/api/data/status');
  return (res.leagues && res.leagues[league]) || null;
}

/* Menunggu pemuatan data di server selesai; UCL bisa sekitar 20 menit. */
export async function waitForLeagueData(league) {
  const deadline = Date.now() + 45 * 60 * 1000;
  let state = null;
  do {
    await sleep(2000);
    state = await leagueDataState(league);
  } while (state && state.state === 'running' && Date.now() < deadline);
  if (state && state.state === 'running') throw new Error('Pemuatan data belum selesai. Coba segarkan lagi nanti.');
  if (state && state.state === 'error') throw new Error(state.message || `Gagal memuat data ${league}.`);
  return state;
}

export const loadingDataText = (league) => `Memuat data ${league} di latar belakang. ${league === 'UCL'
  ? 'Pemuatan pertama bisa sekitar 20 menit karena batas permintaan sumber data.'
  : 'Ini bisa memakan waktu beberapa saat.'} Halaman boleh dibiarkan terbuka atau ditutup, asalkan aplikasinya tetap berjalan.`;
