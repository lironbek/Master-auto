// "תמונת כסף": income, expenses, profit and what is still unpaid, per area (workspace) and in total.
// Reads only existing endpoints: /billing/overview per area and /cc/costs for cloud and AI spend.
import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowLeft, Cloud, Receipt, TrendingDown, TrendingUp, Wallet } from 'lucide-react'
import { api, type CcProject, type CostEntry, type Workspace } from '../api'
import { Card, Empty, ErrorBox, Spinner } from '../components/ui'
import { FirstWorkspace } from '../components/cc'
import AiCosts from '../components/AiCosts'
import ProfitTable from '../components/dash/ProfitTable'
import UnbilledHours from '../components/dash/UnbilledHours'
import { workspaceKind } from '../i18n'
import { useWorkspace } from '../workspace'
import { ils, periodLabel, type BlInsightRow, type BlOverview } from './billing/types'

type AreaRow = { ws: Workspace; ov: BlOverview | null; cloudUsd: number }
type Costs = { entries: CostEntry[]; total_usd: number }

const usd = (n: number) => new Intl.NumberFormat('he-IL', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 }).format(n)
const sum = (a: number[]) => a.reduce((x, y) => x + y, 0)

function MonthBars({ months, revenue, expenses }: { months: string[]; revenue: number[]; expenses: number[] }) {
  const max = Math.max(1, ...revenue, ...expenses)
  return (
    <div className="flex h-44 items-end gap-3" role="img" aria-label="הכנסות מול הוצאות לפי חודש">
      {months.map((m, i) => (
        <div key={m} className="flex flex-1 flex-col items-center gap-1">
          <div className="flex h-36 w-full items-end justify-center gap-1">
            <div className="w-1/3 rounded-t-md bg-emerald-500" style={{ height: `${(revenue[i] / max) * 100}%` }} title={`הכנסות ${ils(revenue[i])}`} />
            <div className="w-1/3 rounded-t-md bg-rose-400" style={{ height: `${(expenses[i] / max) * 100}%` }} title={`הוצאות ${ils(expenses[i])}`} />
          </div>
          <div className="text-[11px] text-slate-500">{periodLabel(m).split(' ')[0]}</div>
        </div>
      ))}
    </div>
  )
}

function Big({ label, value, tone, icon }: { label: string; value: string; tone: string; icon: React.ReactNode }) {
  return (
    <div className="tile flex flex-col gap-2">
      <div className="flex items-center justify-between"><div className="text-sm font-semibold text-slate-700">{label}</div><span className={`icon-tile ${tone}`}>{icon}</span></div>
      <div className="text-2xl font-bold tracking-tight text-slate-900">{value}</div>
    </div>
  )
}

export default function Money() {
  const { workspaces, current, loading } = useWorkspace()
  const [rows, setRows] = useState<AreaRow[] | null>(null)
  const [ins, setIns] = useState<BlInsightRow[]>([])
  const [costs, setCosts] = useState<Costs | null>(null)
  const [projects, setProjects] = useState<CcProject[]>([])
  const [error, setError] = useState<unknown>(null)

  const areas = useMemo(() => workspaces.filter(w => w.kind !== 'trash' && !w.archived_at && (!current || w.id === current.id)), [workspaces, current])

  useEffect(() => {
    if (loading || !areas.length) return
    let alive = true
    const qs = current ? `?workspace_id=${current.id}` : ''
    Promise.all([
      Promise.all(areas.map(ws => api.get<BlOverview>(`/billing/overview?workspace_id=${ws.id}&months=6`).catch(() => null))),
      api.get<Costs>(`/cc/costs${qs}`).catch(() => null),
      api.get<BlInsightRow[]>(`/billing/insights${qs}`).catch(() => []),
      api.get<CcProject[]>(`/cc/projects${qs}`).catch(() => []),
    ]).then(([ovs, c, i, pr]) => {
      if (!alive) return
      setRows(areas.map((ws, k) => ({ ws, ov: ovs[k], cloudUsd: sum((c?.entries ?? []).filter(e => e.workspace_id === ws.id).map(e => Number(e.amount) || 0)) })))
      setCosts(c); setIns(i); setProjects(pr)
    }).catch(err => alive && setError(err))
    return () => { alive = false }
  }, [areas, current, loading])

  if (loading) return <Spinner />
  if (workspaces.length === 0) return <FirstWorkspace />
  if (error && !rows) return <ErrorBox error={error} />
  if (!rows) return <Spinner />

  const withData = rows.filter(r => r.ov)
  const months = withData[0]?.ov?.months ?? []
  const revenue = months.map((_, i) => sum(withData.map(r => r.ov!.revenue[i] ?? 0)))
  const expenses = months.map((_, i) => sum(withData.map(r => r.ov!.expenses[i] ?? 0)))
  const revMonth = sum(withData.map(r => r.ov!.revenue_month))
  const expMonth = sum(withData.map(r => r.ov!.expenses_month))
  const unpaid = sum(withData.map(r => r.ov!.unpaid_total))
  const unpaidCount = sum(withData.map(r => r.ov!.unpaid_count))
  const cloud = costs?.total_usd ?? 0
  const thisMonth = months.length ? periodLabel(months[months.length - 1]) : ''

  // Cloud and AI spend by project, biggest first.
  const byProject = new Map<string, number>()
  for (const e of costs?.entries ?? []) byProject.set(e.project_id ?? '', (byProject.get(e.project_id ?? '') ?? 0) + (Number(e.amount) || 0))
  const projectCosts = [...byProject.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8)
  const owed = ins.filter(r => r.unpaid_total > 0 || r.unbilled_minutes > 0).slice(0, 8)

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">תמונת כסף</h1>
        <p className="text-sm text-slate-500">{current ? `תחום: ${current.name}` : 'כל התחומים'} · {thisMonth}</p>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Big label="הכנסות החודש" value={ils(revMonth)} tone="bg-emerald-100 text-emerald-700" icon={<TrendingUp className="h-4 w-4" />} />
        <Big label="הוצאות החודש" value={ils(expMonth)} tone="bg-rose-100 text-rose-600" icon={<TrendingDown className="h-4 w-4" />} />
        <Big label="רווח החודש" value={ils(revMonth - expMonth)} tone="bg-indigo-100 text-indigo-700" icon={<Wallet className="h-4 w-4" />} />
        <Big label={`ממתין לתשלום (${unpaidCount})`} value={ils(unpaid)} tone="bg-amber-100 text-amber-700" icon={<Receipt className="h-4 w-4" />} />
      </div>

      <ProfitTable />

      <AiCosts />

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="הכנסות מול הוצאות, חצי שנה" className="lg:col-span-2">
          {months.length ? <>
            <MonthBars months={months} revenue={revenue} expenses={expenses} />
            <div className="mt-3 flex gap-4 text-xs text-slate-600"><span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-emerald-500" />הכנסות</span><span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-sm bg-rose-400" />הוצאות</span></div>
          </> : <Empty>אין עדיין חיובים או הוצאות.</Empty>}
        </Card>
        <Card title="עלויות ענן ו־AI" actions={<Link to="/costs" className="text-xs font-semibold text-indigo-600">לפירוט <ArrowLeft className="inline h-3 w-3" /></Link>}>
          <div className="flex items-center gap-3"><span className="icon-tile bg-sky-100 text-sky-700"><Cloud className="h-4 w-4" /></span><div className="text-2xl font-bold">{usd(cloud)}</div></div>
          <p className="mt-1 text-xs text-slate-500">כל מה שנרשם, בדולרים. לא נכלל בהוצאות בשקלים.</p>
          {projectCosts.length > 0 && <ul className="mt-3 space-y-1 text-sm">
            {projectCosts.map(([pid, amt]) => <li key={pid || 'none'} className="flex justify-between"><span className="text-slate-600">{pid ? <Link to={`/projects/${pid}`} className="hover:text-indigo-700">{projects.find(x => x.id === pid)?.name ?? 'פרויקט'}</Link> : 'בלי פרויקט'}</span><span className="font-medium">{usd(amt)}</span></li>)}
          </ul>}
        </Card>
      </div>

      <Card title="לפי תחום">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="text-right text-xs text-slate-500"><th className="py-2">תחום</th><th>הכנסות החודש</th><th>הוצאות החודש</th><th>רווח</th><th>ממתין לתשלום</th><th>לקוחות</th><th>שעות החודש</th><th>ענן ו־AI</th></tr></thead>
            <tbody>
              {rows.map(({ ws, ov, cloudUsd }) => (
                <tr key={ws.id} className="border-t border-slate-100">
                  <td className="py-2 font-medium">{ws.name} <span className="text-xs text-slate-400">{workspaceKind[ws.kind] ?? ws.kind}</span></td>
                  {ov ? <>
                    <td>{ils(ov.revenue_month)}</td><td>{ils(ov.expenses_month)}</td>
                    <td className={ov.revenue_month - ov.expenses_month < 0 ? 'text-rose-600' : 'text-emerald-700'}>{ils(ov.revenue_month - ov.expenses_month)}</td>
                    <td>{ils(ov.unpaid_total)}</td><td>{ov.customers}</td><td>{ov.hours_month}</td>
                  </> : <td colSpan={6} className="text-xs text-slate-400">לא נטען</td>}
                  <td>{usd(cloudUsd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <UnbilledHours />

      <Card title="לקוחות שצריך לגבות מהם" actions={<Link to="/billing/customers" className="text-xs font-semibold text-indigo-600">כל הלקוחות <ArrowLeft className="inline h-3 w-3" /></Link>}>
        {owed.length ? <ul className="divide-y divide-slate-100 text-sm">
          {owed.map(r => (
            <li key={r.customer_id} className="flex items-center justify-between gap-3 py-2">
              <Link to={`/billing/customers/${r.customer_id}`} className="font-medium hover:text-indigo-700">{r.customer_name}</Link>
              <span className="flex gap-3 text-xs text-slate-600">
                {r.unpaid_total > 0 && <span>לא שולם {ils(r.unpaid_total)}</span>}
                {r.unbilled_minutes > 0 && <span>{Math.round(r.unbilled_minutes / 6) / 10} שעות שלא חויבו</span>}
              </span>
            </li>
          ))}
        </ul> : <Empty>אין חובות פתוחים או שעות שלא חויבו.</Empty>}
      </Card>
    </div>
  )
}
