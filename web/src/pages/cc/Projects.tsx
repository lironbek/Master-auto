import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { Plus } from 'lucide-react'
import { api, type CcProject, type Overview as OverviewData } from '../../api'
import { Card, Empty, ErrorBox, Field, Spinner, Table } from '../../components/ui'
import { FirstWorkspace, TonePill } from '../../components/cc'
import { categoryTone, environment, fmtRel, importance, projectCategory, provider as providerName, t } from '../../i18n'
import { BrandIcon, hasBrand } from '../../components/brand'
import { useProfitability } from '../../components/dash/ProfitTable'
import { ils } from '../billing/types'
import { useWorkspace } from '../../workspace'

export default function CcProjects() {
  const { workspaces, current, qs, loading } = useWorkspace()
  const [items, setItems] = useState<CcProject[] | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ workspace_id: '', name: '', description: '', owner: '', importance: 'normal', environment: 'unclassified', budget_usd: 0, category: '' })
  const [archived, setArchived] = useState(false)
  const [note, setNote] = useState('')
  const [cat, setCat] = useState<string>('all')
  const prof = useProfitability()
  const profitOf = (id: string) => prof?.projects.find(r => r.project_id === id)
  async function setCategory(p: CcProject, category: string) {
    try { await api.patch(`/cc/projects/${p.id}`, { category }); setError(null); load() } catch (err) { setError(err) }
  }
  const wsName = (id: string) => workspaces.find(w => w.id === id)?.name ?? '—'
  async function move(p: CcProject, wsId: string) {
    if (!wsId || wsId === p.workspace_id) return
    try { await api.post(`/cc/projects/${p.id}/move`, { workspace_id: wsId }); setNote(`"${p.name}" סווג למרחב "${wsName(wsId)}".`); setError(null); load() } catch (err) { setError(err) }
  }

  const load = () => api.get<OverviewData>(`/cc/overview${qs}`).then(d => setItems(d.projects)).catch(setError)
  useEffect(() => { if (!loading && workspaces.length) load() }, [qs, loading, workspaces.length])

  async function create(e: FormEvent) {
    e.preventDefault()
    try {
      await api.post('/cc/projects', { ...f, workspace_id: f.workspace_id || current?.id || workspaces[0].id })
      setOpen(false); setF({ ...f, name: '', description: '' }); load()
    } catch (err) { setError(err) }
  }

  if (loading) return <Spinner />
  if (workspaces.length === 0) return <FirstWorkspace />
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div><h1 className="text-xl font-bold">פרויקטים</h1><p className="text-sm text-slate-500">מתי עבדו על כל פרויקט לאחרונה, מה מחובר אליו וכמה הוא עולה החודש. הקטגוריה נשמרת מיד כשמשנים אותה.</p></div>
        <button className="btn-primary" onClick={() => setOpen(v => !v)}><Plus className="h-4 w-4" /> פרויקט חדש</button>
      </div>
      <ErrorBox error={error} />
      {note && <div className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-900" role="status">{note}</div>}
      {open && (
        <Card title="פרויקט חדש">
          <form onSubmit={create} className="grid gap-3 md:grid-cols-3">
            <Field label="מרחב"><select className="input" value={f.workspace_id || current?.id || workspaces[0].id} onChange={e => setF({ ...f, workspace_id: e.target.value })}>{workspaces.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}</select></Field>
            <Field label="שם"><input className="input" value={f.name} onChange={e => setF({ ...f, name: e.target.value })} required /></Field>
            <Field label="קטגוריה"><select className="input" value={f.category} onChange={e => setF({ ...f, category: e.target.value })}><option value="">ללא</option>{Object.entries(projectCategory).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
            <Field label="בעלים"><input className="input" value={f.owner} onChange={e => setF({ ...f, owner: e.target.value })} /></Field>
            <Field label="תיאור"><input className="input" value={f.description} onChange={e => setF({ ...f, description: e.target.value })} /></Field>
            <Field label="חשיבות"><select className="input" value={f.importance} onChange={e => setF({ ...f, importance: e.target.value })}>{Object.entries(importance).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
            <Field label="סביבה"><select className="input" value={f.environment} onChange={e => setF({ ...f, environment: e.target.value })}>{Object.entries(environment).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></Field>
            <Field label="תקציב חודשי ($)"><input className="input ltr" type="number" min={0} value={f.budget_usd} onChange={e => setF({ ...f, budget_usd: Number(e.target.value) })} /></Field>
            <div className="flex items-end"><button className="btn-primary">יצירה</button></div>
          </form>
        </Card>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {[['all', 'הכל'], ...Object.entries(projectCategory), ['none', 'בלי קטגוריה']].map(([k, v]) => {
          const n = (items ?? []).filter(p => (archived || p.status === 'active') && (k === 'all' || (k === 'none' ? !p.category : p.category === k))).length
          return <button key={k} type="button" aria-pressed={cat === k} onClick={() => setCat(k)} className={`rounded-full px-3 py-1 text-sm ${cat === k ? 'bg-slate-900 font-semibold text-white' : 'bg-white/80 text-slate-600 ring-1 ring-white'}`}>{v} <span className="opacity-60">{n}</span></button>
        })}
        <label className="mr-auto flex items-center gap-2 text-sm"><input type="checkbox" checked={archived} onChange={e => setArchived(e.target.checked)} /> הצג גם ארכיון</label>
      </div>
      <Card>
        {!items ? <Spinner /> : items.length === 0 ? <Empty>אין פרויקטים במרחב הזה.</Empty> : (
          <Table head={['פרויקט', 'קטגוריה', 'כלים מחוברים', 'פעילות אחרונה', 'רווח החודש', 'מצב', 'מרחב']}>
            {items.filter(p => (archived || p.status === 'active') && (cat === 'all' || (cat === 'none' ? !p.category : p.category === cat)))
              .sort((a, b) => String(b.last_touch?.at ?? '').localeCompare(String(a.last_touch?.at ?? '')))
              .map(p => (
              <tr key={p.id}>
                <td className="px-3 py-2"><Link to={`/projects/${p.id}`} className="font-medium text-indigo-700">{p.name}</Link>{p.status === 'archived' && <span className="badge mr-2 bg-slate-200 text-slate-600">ארכיון</span>}<div className="text-xs text-slate-500">{p.description}</div></td>
                <td className="px-3 py-2"><select className={`rounded-full border-0 px-2 py-1 text-xs font-medium ${p.category ? categoryTone[p.category] : 'bg-slate-100 text-slate-500'}`} value={p.category ?? ''} onChange={e => setCategory(p, e.target.value)} aria-label={`קטגוריה עבור ${p.name}`}><option value="">ללא</option>{Object.entries(projectCategory).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></td>
                <td className="px-3 py-2"><div className="flex flex-wrap items-center gap-1.5">{(p.providers ?? []).length === 0 ? <span className="text-xs text-slate-400">אין</span> : (p.providers ?? []).map(pv => <span key={pv} title={t(providerName, pv)} className="inline-flex items-center gap-1 rounded-md bg-white px-1.5 py-0.5 text-[11px] text-slate-700 ring-1 ring-slate-200">{hasBrand(pv) && <BrandIcon name={pv} className="h-3.5 w-3.5" />}{t(providerName, pv)}</span>)}<span className="text-[11px] text-slate-400">{p.asset_count ?? 0} נכסים</span></div></td>
                <td className="px-3 py-2 text-xs">{p.last_touch?.at ? <><div className="font-medium text-slate-800">{fmtRel(p.last_touch.at)}</div><div className="max-w-[14rem] truncate text-slate-500" title={p.last_touch.title}>{p.last_touch.provider ? `${t(providerName, p.last_touch.provider)} · ` : ''}{p.last_touch.title}</div></> : <span className="text-slate-400">אין פעילות</span>}</td>
                <td className="px-3 py-2 text-xs">{(() => { const r = profitOf(p.id); return r && (r.customer_id || r.month.costs) ? <><div className={`font-semibold ${r.month.profit < 0 ? 'text-rose-600' : 'text-emerald-700'}`}><bdi>{ils(r.month.profit)}</bdi></div><div className="text-slate-400">הכנסות {ils(r.month.income)} · עלויות {ils(r.month.costs)}</div></> : <span className="text-slate-400">{r && !r.customer_id ? 'לא מחובר ללקוח' : '—'}</span> })()}</td>
                <td className="px-3 py-2"><TonePill tone={p.tone}>{p.last_failure ? p.last_failure.title : 'ללא כשל'}</TonePill></td>
                <td className="px-3 py-2"><select className="input w-32 py-1 text-xs" value={p.workspace_id} onChange={e => move(p, e.target.value)} aria-label={`מרחב עבור ${p.name}`}>{workspaces.map(w => <option key={w.id} value={w.id}>{w.name}</option>)}</select></td>
              </tr>
            ))}
          </Table>
        )}
      </Card>
    </div>
  )
}
