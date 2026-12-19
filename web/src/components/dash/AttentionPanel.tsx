// Home screen: everything that needs Liron, most urgent first.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { AlertOctagon, AlertTriangle, CheckCircle2, Info } from 'lucide-react'
import { api } from '../../api'
import { useWorkspace } from '../../workspace'
import { fmtRel } from '../../i18n'
import { ils } from '../../pages/billing/types'
import type { Attention } from './types'

const icon = { bad: <AlertOctagon className="h-4 w-4 text-rose-600" />, warn: <AlertTriangle className="h-4 w-4 text-amber-600" />, info: <Info className="h-4 w-4 text-sky-600" /> }

export default function AttentionPanel() {
  const { qs, workspaces, loading } = useWorkspace()
  const [d, setD] = useState<Attention | null>(null)
  const [all, setAll] = useState(false)
  useEffect(() => {
    if (loading || !workspaces.length) return
    let alive = true
    api.get<Attention>(`/cc/attention${qs}`).then(x => alive && setD(x)).catch(() => alive && setD(null))
    return () => { alive = false }
  }, [qs, loading, workspaces.length])
  if (!d) return null
  const shown = all ? d.items : d.items.slice(0, 6)
  return (
    <section className="card p-4" aria-label="מה דורש טיפול">
      <div className="mb-3 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-slate-700">מה דורש טיפול</h2>
        <div className="flex gap-2 text-xs">
          {d.counts.bad > 0 && <span className="chip bg-rose-100 text-rose-700">{d.counts.bad} דחוף</span>}
          {d.counts.warn > 0 && <span className="chip bg-amber-100 text-amber-800">{d.counts.warn} לבדוק</span>}
          {d.counts.info > 0 && <span className="chip bg-sky-100 text-sky-700">{d.counts.info} לידיעה</span>}
        </div>
      </div>
      {d.items.length === 0 ? (
        <p className="flex items-center gap-2 text-sm text-emerald-700"><CheckCircle2 className="h-4 w-4" /> הכל תקין. אין תקלות, חובות באיחור או שעות שמחכות לחיוב.</p>
      ) : (
        <ul className="divide-y divide-slate-100">
          {shown.map((i, k) => (
            <li key={`${i.kind}-${k}`} className="flex items-start gap-3 py-2">
              <span className="mt-0.5">{icon[i.level]}</span>
              <div className="min-w-0 flex-1">
                {i.link ? <Link to={i.link} className="text-sm font-medium text-slate-800 hover:text-indigo-700">{i.title}</Link> : <span className="text-sm font-medium text-slate-800">{i.title}</span>}
                <div className="text-xs text-slate-500">{[i.amount ? ils(i.amount) : '', i.detail ?? '', i.at ? fmtRel(i.at) : ''].filter(Boolean).join(' · ')}</div>
              </div>
            </li>
          ))}
        </ul>
      )}
      {d.items.length > 6 && <button className="mt-2 text-xs font-semibold text-indigo-600" onClick={() => setAll(v => !v)}>{all ? 'פחות' : `עוד ${d.items.length - 6}`}</button>}
    </section>
  )
}
