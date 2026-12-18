export type OfficeStatus = 'idle' | 'running' | 'done' | 'error'
export interface OfficeFloor { id: string; name: string; ord: number; kind: string }
export interface OfficeAgent {
  id: string; name: string; role: string; office_id: string | null; color: string | null; ord: number
  trigger_id: string | null; schedule: string | null; summary: string | null
  status: OfficeStatus | string; task: string | null; updated_at: number | string | null; is_manager: boolean
}
export interface OfficeEvent { id: number | string; agent_id: string; status: string; task: string | null; ts: number }
export interface OfficeDoc { id: number | string; agent_id: string; title: string; kind: string; url: string | null; chars: number }
export interface OfficeState { offices: OfficeFloor[]; agents: OfficeAgent[]; events: OfficeEvent[]; docs: OfficeDoc[]; admin: boolean; chat: boolean }
