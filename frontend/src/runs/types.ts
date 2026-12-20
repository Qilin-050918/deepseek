import type { Effort } from '../api'

export interface RunInput {
  request_id: string
  parent_id: string | null
  text: string
  models: string[]
  effort: Effort
  confirmed: true
}

export interface RunEvent {
  run_id: string
  seq: number
  candidate_id: string | null
  type: string
  data: { text?: string; head_id?: string; message?: string; status?: string; effort?: Effort; total_tokens?: number }
}

export type Status = 'running' | 'completed' | 'cancelled' | 'failed' | 'interrupted'

export interface Snapshot {
  id: string
  chat_id: string
  input: RunInput
  status: Status
  seq: number
  candidate_id: string
  answer: string
  head_id: string | null
  error: string | null
  effort?: Effort
  usage?: { total_tokens?: number } | null
}

export interface Turn {
  id: string
  input: RunInput
  status: Status
  answers: Record<string, string>
  error?: string
  effort?: Effort
  tokens?: number
}
