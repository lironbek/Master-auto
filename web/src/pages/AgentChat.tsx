import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { Bot, Loader2, LogOut, Send } from 'lucide-react'
import { api, ApiError } from '../api'
import { useAuth } from '../auth'
import { ErrorBox, Spinner } from '../components/ui'
import { fmtDate } from '../i18n'

interface AgentStatus {
  slug: string
  display_name?: string
  known: boolean
  configured: boolean
}

interface Conversation {
  id: string
  agent_slug: string
  title: string
  created_at: string
  updated_at: string
  message_count?: number
}

interface ChatMessage {
  id: string
  conversation_id: string
  role: 'user' | 'assistant'
  content: string
  delivery_status: 'pending' | 'delivered' | 'failed'
  delivery_error?: string | null
  created_at: string
}

const POLL_MS = 4000

export default function AgentChat({ minimal = false }: { minimal?: boolean }) {
  const { agentSlug = 'telm' } = useParams()
  const { me, logout } = useAuth()
  const slug = agentSlug.toLowerCase()

  const [agent, setAgent] = useState<AgentStatus | null>(null)
  const [conversation, setConversation] = useState<Conversation | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(true)
  const [sending, setSending] = useState(false)
  const [waiting, setWaiting] = useState(false)
  const [error, setError] = useState<unknown>(null)
  const [sendError, setSendError] = useState<string | null>(null)

  const bottomRef = useRef<HTMLDivElement>(null)
  const messagesRef = useRef<ChatMessage[]>([])
  const conversationRef = useRef<Conversation | null>(null)

  useEffect(() => { messagesRef.current = messages }, [messages])
  useEffect(() => { conversationRef.current = conversation }, [conversation])

  const scrollBottom = useCallback(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [])

  const bootstrap = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const active = await api.get<{ conversation: Conversation; agent: AgentStatus }>(
        `/agent-chat/${slug}/conversations/active`,
      )
      setAgent(active.agent)
      setConversation(active.conversation)
      const msgs = await api.get<{ messages: ChatMessage[]; agent: AgentStatus }>(
        `/agent-chat/${slug}/messages?conversation_id=${encodeURIComponent(active.conversation.id)}`,
      )
      setMessages(msgs.messages)
      setAgent(msgs.agent)
      const last = msgs.messages[msgs.messages.length - 1]
      setWaiting(Boolean(last && last.role === 'user' && last.delivery_status === 'delivered'))
    } catch (err) {
      setError(err)
    } finally {
      setLoading(false)
    }
  }, [slug])

  useEffect(() => { bootstrap() }, [bootstrap])

  useEffect(() => { scrollBottom() }, [messages, waiting, scrollBottom])

  useEffect(() => {
    if (!conversation) return
    const tick = async () => {
      const conv = conversationRef.current
      const msgs = messagesRef.current
      if (!conv) return
      const after = msgs.length ? msgs[msgs.length - 1].created_at : undefined
      const qs = after
        ? `conversation_id=${encodeURIComponent(conv.id)}&after=${encodeURIComponent(after)}`
        : `conversation_id=${encodeURIComponent(conv.id)}`
      try {
        const data = await api.get<{ messages: ChatMessage[]; agent: AgentStatus }>(
          `/agent-chat/${slug}/messages?${qs}`,
        )
        setAgent(data.agent)
        if (after) {
          if (data.messages.length) {
            setMessages(prev => {
              const known = new Set(prev.map(m => m.id))
              const fresh = data.messages.filter(m => !known.has(m.id))
              return fresh.length ? [...prev, ...fresh] : prev
            })
            if (data.messages.some(m => m.role === 'assistant')) setWaiting(false)
          }
        } else {
          setMessages(data.messages)
        }
      } catch {
        /* polling failures are silent; next tick retries */
      }
    }
    const id = window.setInterval(tick, POLL_MS)
    return () => window.clearInterval(id)
  }, [conversation, slug])

  async function send(e?: FormEvent) {
    e?.preventDefault()
    const text = input.trim()
    if (!text || sending || !conversation) return
    if (agent && !agent.configured) {
      setSendError('חיבור הסוכן עדיין לא הוגדר בשרת (חסרים משתני סביבה).')
      return
    }
    setSending(true)
    setWaiting(true)
    setSendError(null)
    setInput('')
    try {
      const r = await api.post<{ success: boolean; message: ChatMessage; error?: string; agent: AgentStatus }>(
        `/agent-chat/${slug}/send`,
        { conversation_id: conversation.id, text },
      )
      setAgent(r.agent)
      setMessages(prev => [...prev, r.message])
      if (!r.success) {
        setWaiting(false)
        setSendError(r.error === 'webhook_unreachable:ConnectTimeout'
          || (r.error || '').startsWith('webhook_')
          ? 'לא הצלחנו להגיע לסוכן. נסו שוב בעוד רגע.'
          : (r.error || 'שליחת ההודעה נכשלה'))
      }
    } catch (err) {
      setWaiting(false)
      if (err instanceof ApiError && err.status === 503) {
        const detail = err.detail as { message?: string; agent?: AgentStatus } | string
        if (detail && typeof detail === 'object') {
          if (detail.agent) setAgent(detail.agent)
          setSendError(detail.message || 'חיבור הסוכן לא מוגדר עדיין.')
        } else {
          setSendError('חיבור הסוכן לא מוגדר עדיין.')
        }
      } else {
        setSendError(err instanceof Error ? err.message : 'שליחת ההודעה נכשלה')
      }
    } finally {
      setSending(false)
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      void send()
    }
  }

  const title = agent?.display_name || slug
  const notConfigured = agent && !agent.configured

  const shell = (
    <div className={`flex flex-col ${minimal ? 'min-h-screen' : 'h-[calc(100vh-8rem)] min-h-[28rem]'}`}>
      <header className={`flex items-center justify-between gap-3 ${minimal ? 'border-b border-white/70 bg-white/70 px-4 py-3 backdrop-blur' : 'mb-3'}`}>
        <div className="flex items-center gap-3">
          <span className="grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-teal-500 to-indigo-500 text-white shadow-md">
            <Bot className="h-5 w-5" />
          </span>
          <div>
            <h1 className="text-lg font-bold">{title}</h1>
            <p className="text-xs text-slate-500">
              {minimal
                ? (me?.user.display_name || me?.user.email || 'משתמש סוכן')
                : 'שיחה עם סוכן חיצוני (Grok Bot)'}
            </p>
          </div>
        </div>
        {minimal ? (
          <button type="button" onClick={logout} className="btn-secondary text-sm">
            <LogOut className="h-4 w-4" /> יציאה
          </button>
        ) : (
          <Link to="/users" className="text-xs text-slate-500 hover:text-indigo-600">ניהול משתמשים</Link>
        )}
      </header>

      {notConfigured && (
        <div className="mx-4 mb-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900 md:mx-0">
          חיבור הסוכן עדיין לא הוגדר. יש להגדיר בשרת את
          {' '}<span className="ltr font-mono text-xs">{slug.toUpperCase()}_AGENT_WEBHOOK_URL</span>
          {' '}ו־<span className="ltr font-mono text-xs">{slug.toUpperCase()}_AGENT_WEBHOOK_SECRET</span>.
        </div>
      )}

      <ErrorBox error={error} />

      <div className={`flex min-h-0 flex-1 flex-col ${minimal ? 'mx-auto w-full max-w-3xl px-4 pb-4' : ''}`}>
        <div className="card flex min-h-0 flex-1 flex-col overflow-hidden">
          <div className="flex-1 space-y-3 overflow-y-auto p-4">
            {loading ? <Spinner label="טוען שיחה…" /> : messages.length === 0 ? (
              <div className="rounded-xl border border-dashed border-slate-200 p-6 text-center text-sm text-slate-500">
                שלחו הודעה ראשונה ל־{title}.
              </div>
            ) : (
              messages.map(m => (
                <div
                  key={m.id}
                  className={`flex ${m.role === 'user' ? 'justify-start' : 'justify-end'}`}
                >
                  <div className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm whitespace-pre-wrap ${
                    m.role === 'user'
                      ? 'bg-indigo-600 text-white'
                      : 'bg-slate-100 text-slate-800'
                  }`}>
                    <div>{m.content}</div>
                    <div className={`mt-1 text-[10px] ${m.role === 'user' ? 'text-indigo-100' : 'text-slate-400'}`}>
                      {fmtDate(m.created_at)}
                      {m.role === 'user' && m.delivery_status === 'failed' && ' · שליחה נכשלה'}
                      {m.role === 'user' && m.delivery_status === 'pending' && ' · בשליחה…'}
                    </div>
                  </div>
                </div>
              ))
            )}
            {waiting && (
              <div className="flex justify-end">
                <div className="inline-flex items-center gap-2 rounded-2xl bg-slate-100 px-3 py-2 text-sm text-slate-500">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" /> מחכה לתשובה…
                </div>
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          <form onSubmit={send} className="border-t border-slate-100 p-3">
            {sendError && (
              <div className="mb-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-800">{sendError}</div>
            )}
            <div className="flex items-end gap-2">
              <textarea
                className="input min-h-[2.75rem] flex-1 resize-none"
                rows={2}
                value={input}
                onChange={e => setInput(e.target.value)}
                onKeyDown={onKeyDown}
                placeholder="כתבו הודעה… (Enter לשליחה, Shift+Enter לשורה חדשה)"
                disabled={sending || Boolean(notConfigured)}
                aria-label="הודעה"
              />
              <button className="btn-primary" type="submit" disabled={sending || !input.trim() || Boolean(notConfigured)} aria-label="שלח">
                <Send className="h-4 w-4" />
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  )

  if (minimal) {
    return <div className="min-h-screen bg-[#f6f5f2]">{shell}</div>
  }
  return shell
}
