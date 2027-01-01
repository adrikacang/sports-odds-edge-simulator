/* Aksi cek skor dan closing odds, dipakai di Ringkasan dan Cek Skor. */
import { useState } from 'react';
import { STATUS, api, count, signedMoney, tone } from './lib.js';
import { Empty, List, Notice, Table, TaskStatus, useTask } from './ui.jsx';

export function Outcome({ result }) {
  if (!result) return null;
  const settled = result.settled || [];
  const errors = result.errors || [];
  return (
    <div className="card" aria-live="polite">
      <h3>Hasil pengecekan skor</h3>
      <p>Diperiksa: {count(result.checked)} · diselesaikan: {count(settled.length)} · masih menunggu: {count(result.still_pending)}</p>
      {settled.length ? (
        <Table caption="Taruhan yang diselesaikan" rows={settled} columns={[
          { label: 'No.', num: true, get: (r) => r.bet_id },
          { label: 'Laga', get: (r) => r.match },
          { label: 'Skor', get: (r) => r.score },
          { label: 'Status', get: (r) => STATUS[r.status] || r.status },
          { label: 'Laba/rugi', num: true, get: (r) => signedMoney(r.pnl), tone: (r) => tone(r.pnl) },
        ]} />
      ) : <Empty>Belum ada taruhan yang bisa diselesaikan.</Empty>}
      {errors.length > 0 && <Notice level="bad">Kendala:<List items={errors} /></Notice>}
    </div>
  );
}

export function ScoreActions({ applyAccount, loadAccount, children }) {
  const task = useTask();
  const [outcome, setOutcome] = useState(null);
  const [closing, setClosing] = useState(null);

  const check = () => task.run('Mengecek skor…', async () => {
    setClosing(null);
    const result = await api('/api/check-scores', {});
    setOutcome(result);
    applyAccount(result.account);
  });
  const capture = () => task.run('Mengambil closing odds…', async () => {
    setClosing(null);
    setClosing(await api('/api/closing-snapshot', {}));
    await loadAccount();
  });
  const errors = (closing && closing.errors) || [];

  return (
    <>
      <div className="actions">
        <button type="button" className="primary" onClick={check} disabled={task.busy}>Cek skor sekarang</button>
        <button type="button" onClick={capture} disabled={task.busy}>Ambil closing odds</button>
        {children}
      </div>
      <TaskStatus task={task} />
      {closing && (
        <Notice level={errors.length ? 'warning' : 'good'} role="status">
          Closing odds tersimpan: {count(closing.captured)}.
          {errors.length > 0 && <List items={errors} />}
        </Notice>
      )}
      <Outcome result={outcome} />
    </>
  );
}
