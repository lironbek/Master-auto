// Profit per project: income from the linked billing customer against cloud, AI and other costs (ILS).
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft } from 'lucide-react'
import { api } from '../../api'
import { useWorkspace } from '../../workspace'
import { Sparkline } from '../charts'
import { categoryTone, projectCategory } from '../../i18n'
import { ils, periodLabel } from '../../pages/billing/types'
import type { Profitability } from './types'

export function useProfitability() {
  const { qs, workspaces, loading } = useWorkspace()
  const [d, setD] = useState<Profitability | null>(null)
  useEffect(() => {
    if (loading || !workspaces.length) return
    let alive = true
    api.get<Profitability>(`/cc/profitability${qs}`).then(x => alive && setD(x)).catch(() => alive && setD(null))
    return () => { alive = false }
  }, [qs, loading, workspaces.length])
  return d
}

export default function ProfitTable({ limit, compact = false }: { limit?: number; compact?: boolean }) {
  const d = useProfitability()
  if (!d) return null
  const rows = d.projects.filter(r => r.period.income || r.period.costs || r.customer_id)
  const shown = limit ? rows.slice(0, limit) : rows
  const month = d.months.length ? periodLabel(d.months[d.months.length - 1]) : ''
  return (
    <section className="card p-4" aria-label="רווחיות לפי פרויקט">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-700">רווחיות לפי פרויקט · {month}</h2>
        {compact ? <Link to="/money" className="text-xs font-semibold text-indigo-600">לכל הפרויקטים <ArrowLeft className="inline h-3 w-3" /></Link>
          : <span className="text-xs text-slate-500">חצי שנה: הכנסות {ils(d.totals.income)} · עלויות {ils(d.totals.costs)} · רווח {ils(d.totals.profit)}</span>}
      </div>
      {shown.length === 0 ? (
        <p className="text-sm text-slate-500">עוד אין פרויקט שמחובר ללקוח חיוב. בעמוד של כל פרויקט אפשר לבחור את הלקוח, ואז יופיעו כאן הכנסות מול עלויות.</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-right text-xs text-slate-500"><th className="py-2">פרויקט</th><th>הכנסות</th><th>עלויות</th><th>רווח</th>{!compact && <th>חצי שנה</th>}{!compact && <th>מגמה</th>}</tr></thead>
            <tbody>
              {shown.map(r => (
                <tr key={r.project_id} className="border-t border-slate-100">
                  <td className="py-2">
                    <Link to={`/projects/${r.project_id}`} className="font-medium text-indigo-700">{r.project_name}</Link>
                    {r.category && <span className={`mr-2 rounded-full px-2 py-0.5 text-[11px] ${categoryTone[r.category] ?? ''}`}>{projectCategory[r.category] ?? r.category}</span>}
                    <div className="text-xs text-slate-500">{r.customer_name ? `לקוח: ${r.customer_name}${r.shared_with ? ` (מתחלק עם עוד ${r.shared_with})` : ''}` : 'לא מחובר ללקוח'}</div>
                  </td>
                  <td><bdi>{ils(r.month.income)}</bdi></td>
                  <td><bdi>{ils(r.month.costs)}</bdi></td>
                  <td className={r.month.profit < 0 ? 'font-semibold text-rose-600' : 'font-semibold text-emerald-700'}><bdi>{ils(r.month.profit)}</bdi></td>
                  {!compact && <td className="text-xs"><bdi>{ils(r.period.profit)}</bdi>{r.period.margin !== null && <span className="text-slate-400"> · {r.period.margin}%</span>}</td>}
                  {!compact && <td><Sparkline values={r.profit} tone={r.period.profit < 0 ? 'rose' : 'teal'} width={90} height={28} /></td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {!compact && d.unlinked.length > 0 && <p className="mt-2 text-xs text-slate-500">{d.unlinked.length} פרויקטים עוד לא מחוברים ללקוח חיוב, ולכן ההכנסות שלהם לא נספרות.</p>}
    </section>
  )
}
