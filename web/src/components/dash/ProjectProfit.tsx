// Project page: link the project to its billing customer and see income against costs, six months.
import { useEffect, useState } from 'react'
import { api } from '../../api'
import { Card } from '../ui'
import { ils, periodLabel, type BlCustomer } from '../../pages/billing/types'
import type { Profitability } from './types'

export default function ProjectProfit({ projectId, customerId, onLinked }: { projectId: string; customerId?: string | null; onLinked: () => void }) {
  const [d, setD] = useState<Profitability | null>(null)
  const [customers, setCustomers] = useState<BlCustomer[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const load = () => api.get<Profitability>('/cc/profitability').then(setD).catch(() => setD(null))
  useEffect(() => { load(); api.get<BlCustomer[]>('/billing/customers').then(setCustomers).catch(() => setCustomers([])) }, [projectId, customerId])
  const r = d?.projects.find(x => x.project_id === projectId)
  async function link(id: string) {
    setBusy(true); setError('')
    try { await api.patch(`/cc/projects/${projectId}`, { bl_customer_id: id }); await load(); onLinked() } catch { setError('השמירה נכשלה.') } finally { setBusy(false) }
  }
  const max = r ? Math.max(1, ...r.income, ...r.costs) : 1
  return (
    <Card title="רווחיות">
      <div className="mb-3 flex flex-wrap items-center gap-2 text-sm">
        <span className="text-slate-600">ההכנסות מגיעות מהחיובים של הלקוח:</span>
        <select className="input w-56 py-1 text-sm" value={customerId ?? ''} disabled={busy} onChange={e => link(e.target.value)} aria-label="לקוח חיוב של הפרויקט">
          <option value="">לא מחובר</option>
          {customers.filter(c => c.status !== 'closed').map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
        {r?.shared_with ? <span className="text-xs text-slate-500">הלקוח מחובר לעוד {r.shared_with} פרויקטים, וההכנסה מתחלקת שווה ביניהם.</span> : null}
        {error && <span className="text-xs text-rose-600">{error}</span>}
      </div>
      {!r ? <p className="text-sm text-slate-500">טוען…</p> : (
        <>
          <div className="grid grid-cols-3 gap-3 text-sm">
            <div><div className="text-xs text-slate-500">הכנסות החודש</div><div className="text-lg font-bold">{ils(r.month.income)}</div></div>
            <div><div className="text-xs text-slate-500">עלויות החודש</div><div className="text-lg font-bold">{ils(r.month.costs)}</div><div className="text-[11px] text-slate-400">ענן ו־AI {ils(r.month.cloud)} · הוצאות {ils(r.month.expenses)}</div></div>
            <div><div className="text-xs text-slate-500">רווח החודש</div><div className={`text-lg font-bold ${r.month.profit < 0 ? 'text-rose-600' : 'text-emerald-700'}`}>{ils(r.month.profit)}</div>{r.period.margin !== null && <div className="text-[11px] text-slate-400">חצי שנה: {r.period.margin}% רווח</div>}</div>
          </div>
          <div className="mt-4 flex h-28 items-end gap-2" role="img" aria-label="הכנסות מול עלויות לפי חודש">
            {r.months.map((m, i) => (
              <div key={m} className="flex flex-1 flex-col items-center gap-1">
                <div className="flex h-24 w-full items-end justify-center gap-0.5">
                  <div className="w-1/3 rounded-t bg-emerald-500" style={{ height: `${(r.income[i] / max) * 100}%` }} title={`הכנסות ${ils(r.income[i])}`} />
                  <div className="w-1/3 rounded-t bg-rose-400" style={{ height: `${(r.costs[i] / max) * 100}%` }} title={`עלויות ${ils(r.costs[i])}`} />
                </div>
                <div className="text-[10px] text-slate-500">{periodLabel(m).split(' ')[0]}</div>
              </div>
            ))}
          </div>
          <p className="mt-2 text-[11px] text-slate-400">עלויות: רשומות העלות של הפרויקט (בהמרה לשקלים) והוצאות שמשויכות אליו או ללקוח שלו.</p>
        </>
      )}
    </Card>
  )
}
