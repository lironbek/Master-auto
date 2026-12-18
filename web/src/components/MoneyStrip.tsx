// Home screen: this month's money for the area that is picked, with a link to the full money page.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, Receipt, TrendingDown, TrendingUp, Wallet } from 'lucide-react'
import { api } from '../api'
import { useWorkspace } from '../workspace'
import { ils, periodLabel, type BlOverview } from '../pages/billing/types'

export default function MoneyStrip() {
  const { qs, workspaces, loading } = useWorkspace()
  const [d, setD] = useState<BlOverview | null>(null)
  useEffect(() => {
    if (loading || !workspaces.length) return
    let alive = true
    api.get<BlOverview>(`/billing/overview${qs}`).then(x => alive && setD(x)).catch(() => alive && setD(null))
    return () => { alive = false }
  }, [qs, loading, workspaces.length])
  if (!d) return null
  const profit = d.revenue_month - d.expenses_month
  const month = d.months.length ? periodLabel(d.months[d.months.length - 1]) : ''
  const cell = (label: string, value: string, icon: React.ReactNode, tint: string, cls = 'text-slate-900') => (
    <div className="flex items-center gap-3">
      <span className={`icon-tile ${tint}`}>{icon}</span>
      <div><div className="text-xs text-slate-500">{label}</div><div className={`text-lg font-bold ${cls}`}>{value}</div></div>
    </div>
  )
  return (
    <section className="card p-4" aria-label="הכסף החודש">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-700">הכסף ב{month}</h2>
        <Link to="/money" className="text-xs font-semibold text-indigo-600">לתמונת הכסף <ArrowLeft className="inline h-3 w-3" /></Link>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {cell('הכנסות', ils(d.revenue_month), <TrendingUp className="h-4 w-4" />, 'bg-emerald-100 text-emerald-700')}
        {cell('הוצאות', ils(d.expenses_month), <TrendingDown className="h-4 w-4" />, 'bg-rose-100 text-rose-600')}
        {cell('רווח', ils(profit), <Wallet className="h-4 w-4" />, 'bg-indigo-100 text-indigo-700', profit < 0 ? 'text-rose-600' : 'text-emerald-700')}
        {cell(`ממתין לתשלום (${d.unpaid_count})`, ils(d.unpaid_total), <Receipt className="h-4 w-4" />, 'bg-amber-100 text-amber-700')}
      </div>
    </section>
  )
}
