export interface ProfitRow {
  project_id: string; project_name: string; workspace_id: string; category: string
  customer_id: string | null; customer_name: string; shared_with: number
  months: string[]; income: number[]; costs: number[]; profit: number[]
  month: { income: number; costs: number; profit: number; cloud: number; expenses: number }
  period: { income: number; costs: number; profit: number; margin: number | null }
}
export interface Profitability { months: string[]; projects: ProfitRow[]; unlinked: string[]; totals: { income: number; costs: number; profit: number } }
export interface AttentionItem { kind: string; level: 'bad' | 'warn' | 'info'; title: string; detail?: string; at?: string | null; link?: string; amount?: number; minutes?: number; customer_id?: string; workspace_id: string }
export interface Attention { items: AttentionItem[]; counts: { bad: number; warn: number; info: number } }
