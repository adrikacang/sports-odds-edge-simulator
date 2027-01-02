import { useRef, useState, useSyncExternalStore } from 'react';
import { clockTime, count, duration } from './lib.js';

export const Notice = ({ level = '', children, ...rest }) => <div className={`notice ${level}`} {...rest}>{children}</div>;
export const Loading = ({ children }) => <p className="loading">{children}</p>;
export const Empty = ({ children }) => <p className="empty">{children}</p>;

export const ErrorBox = ({ error, retry }) => (
  <Notice level="bad" role="alert">
    {error.message || String(error)}
    {retry && <div className="actions"><button type="button" onClick={retry}>Coba lagi</button></div>}
  </Notice>
);

export const List = ({ items }) => <ul>{items.map((item, i) => <li key={i}>{String(item)}</li>)}</ul>;

/* Satu permintaan pada satu waktu, dengan status memuat dan error. */
export function useTask() {
  const [state, setState] = useState({ busy: false, label: '', error: null });
  const running = useRef(false);
  const run = async (label, task) => {
    if (running.current) return;
    running.current = true;
    setState({ busy: true, label, error: null });
    try {
      await task();
      setState({ busy: false, label: '', error: null });
    } catch (error) {
      setState({ busy: false, label: '', error });
    } finally {
      running.current = false;
    }
  };
  const fail = (message) => setState({ busy: false, label: '', error: new Error(message) });
  const clear = () => setState((s) => (s.busy ? s : { busy: false, label: '', error: null }));
  return { ...state, run, fail, clear };
}

/* Satu detak per detik untuk semua hitung mundur di halaman. */
const listeners = new Set();
let now = Date.now();
let ticking = null;
const subscribe = (listener) => {
  listeners.add(listener);
  if (!ticking) {
    now = Date.now();
    ticking = setInterval(() => { now = Date.now(); listeners.forEach((notify) => notify()); }, 1000);
  }
  return () => {
    listeners.delete(listener);
    if (!listeners.size) { clearInterval(ticking); ticking = null; }
  };
};
export const useNow = () => useSyncExternalStore(subscribe, () => now);

/* Hitung mundur ke `to`. `children` tampil setelah waktunya lewat. */
export function Countdown({ to, before = '', digital = false, children = null }) {
  const left = new Date(to).getTime() - useNow();
  return left > 0 ? <span role="timer">{before}{digital ? clockTime(left) : duration(left)}</span> : children;
}

export const TaskStatus = ({ task }) => (
  <div role="status" aria-live="polite">
    {task.busy && <Loading>{task.label}</Loading>}
    {task.error && <ErrorBox error={task.error} />}
  </div>
);

export const Tile = ({ label, value, sub, cls }) => (
  <div className="tile">
    <span>{label}</span>
    <strong className={cls || undefined}>{value}</strong>
    {sub && <small>{sub}</small>}
  </div>
);

export function Table({ caption, columns, rows, rowKey, className }) {
  return (
    <div className={`table-wrap ${className || ''}`} tabIndex={0} role="region" aria-label={caption}>
      <table>
        <thead>
          <tr>{columns.map((c) => <th key={c.label} scope="col" className={c.num ? 'num' : undefined}>{c.label}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={rowKey ? rowKey(row) : i}>
              {columns.map((c) => (
                <td key={c.label} className={[c.num && 'num', c.wrap && 'wrap', c.tone && c.tone(row)].filter(Boolean).join(' ') || undefined}>
                  {c.get(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* Tabel panjang yang dibagi per halaman. */
export function PagedTable({ rows, unit, size = 25, ...table }) {
  const [page, setPage] = useState(0);
  const pages = Math.max(1, Math.ceil(rows.length / size));
  const at = Math.min(page, pages - 1); // saringan bisa memendekkan daftarnya
  const total = `${count(rows.length)} ${unit}`;
  return (
    <>
      <Table {...table} rows={rows.slice(at * size, (at + 1) * size)} />
      <div className="pager">
        {pages > 1 && <button type="button" disabled={at === 0} onClick={() => setPage(at - 1)}>Sebelumnya</button>}
        <span className="muted" aria-live="polite">{pages > 1 ? `Halaman ${at + 1} dari ${pages} (${total})` : total}</span>
        {pages > 1 && <button type="button" disabled={at === pages - 1} onClick={() => setPage(at + 1)}>Berikutnya</button>}
      </div>
    </>
  );
}
