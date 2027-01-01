import { useRef, useState } from 'react';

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
