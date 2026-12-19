// Hours logged that no issued charge has picked up yet, per customer and month,
// with a button that builds the month's draft charge. A draft is never sent by itself.
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { useWorkspace } from '../../workspace'
import { periodLabel, type BlCustomer, type BlHoursReport } from '../../pages/billing/types'

type Row = { customer_id: string; name: string; workspace_id: string; month: string; minutes: number }

export default function UnbilledHours() {
  const { current, workspaces, loading } = useWorkspace()
  const [rows, setRows] = useState<Row[] | null>(null)
  const [done, setDone] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState('')
  const load = useCallback(async () => {
    const from = new Date(); from.setMonth(from.getMonth() - 5); from.setDate(1)
    const ws = current ? `workspace_id=${current.id}&` : ''
    const [rep, customers] = await Promise.all([
      api.get<BlHoursReport>(`/billing/reports/hours?${ws}from=${from.toISOString().slice(0, 10)}&to=${new Date().toISOString().slice(0, 10)}`),
      api.get<BlCustomer[]>(`/billing/customers${current ? `?workspace_id=${current.id}` : ''}`),
    ])
    const cws = new Map(customers.map(c => [c.id, c]))
    const acc = new Map<string, Row>()
    for (const e of rep.entries) {
      if (e.billed) continue
      const m = e.entry_date.slice(0, 7), k = `${e.customer_id}|${m}`
      const cur = acc.get(k) ?? { customer_id: e.customer_id, name: e.customer_name, workspace_id: cws.get(e.customer_id)?.workspace_id ?? '', month: m, minutes: 0 }
      cur.minutes += e.minutes
      acc.set(k, cur)
    }
    setRows([...acc.values()].filter(r => r.minutes > 0 && r.workspace_id).sort((a, b) => b.month.localeCompare(a.month) || b.minutes - a.minutes))
  }, [current])
  useEffect(() => { if (!loading && workspaces.length) load().catch(() => setRows([])) }, [load, loading, workspaces.length])

  async function draft(r: Row) {
    const k = `${r.customer_id}|${r.month}`
    setBusy(k)
    try {
      await api.post('/billing/charges/generate', { workspace_id: r.workspace_id, period: r.month, customer_id: r.customer_id })
      setDone(d => ({ ...d, [k]: 'טיוטה מוכנה' }))
    } catch { setDone(d => ({ ...d, [k]: 'לא הצלחתי ליצור טיוטה' })) } finally { setBusy('') }
  }

  if (!rows) return null
  return (
    <section className="card p-4" aria-label="שעות שלא חויבו">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-700">שעות שעוד לא חויבו</h2>
        <Link to="/billing/charges" className="text-xs font-semibold text-indigo-600">לחיובים</Link>
      </div>
      {rows.length === 0 ? <p className="text-sm text-slate-500">כל השעות של חצי השנה האחרונה כבר בחיובים שהופקו.</p> : (
        <ul className="divide-y divide-slate-100 text-sm">
          {rows.map(r => {
            const k = `${r.customer_id}|${r.month}`
            return (
              <li key={k} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <div><Link to={`/billing/customers/${r.customer_id}`} className="font-medium text-slate-800 hover:text-indigo-700">{r.name}</Link> <span className="text-xs text-slate-500">· {periodLabel(r.month)} · {Math.floor(r.minutes / 60)}:{String(r.minutes % 60).padStart(2, '0')} שעות</span></div>
                {done[k] ? <Link to="/billing/charges" className="text-xs font-semibold text-emerald-700">{done[k]}</Link>
                  : <button className="btn-secondary px-2 py-1 text-xs" disabled={busy === k} onClick={() => draft(r)}>{busy === k ? 'יוצר…' : 'טיוטת חיוב'}</button>}
              </li>
            )
          })}
        </ul>
      )}
      <p className="mt-2 text-[11px] text-slate-400">הטיוטה כוללת גם את המנויים של הלקוח לאותו חודש, כמו בהפקה החודשית. היא לא נשלחת ללקוח עד שמשנים אותה ל"הופק".</p>
    </section>
  )
}
