import type { Effort } from '../api'

export interface RunInput {
  request_id: string
  parent_id: string | null
  regenerate_id?: string
  attachment_ids?: string[]
  kb_id?: string | null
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
  data: {
    text?: string; head_id?: string; question_id?: string; message?: string; status?: string; effort?: Effort; total_tokens?: number
    node?: string; model?: string; tool?: string; summary?: string; count?: number; elapsed_ms?: number
    id?: number; title?: string; url?: string; file_id?: string; locator?: string
  }
}

export type Status = 'running' | 'completed' | 'cancelled' | 'failed' | 'interrupted'

interface RecordInfo {
  id: string
  input: RunInput
  status: Status
  effort?: Effort
  trace?: RunEvent[]
  question_id?: string
  versions?: string[]
}

export interface Snapshot extends RecordInfo {
  chat_id: string
  seq: number
  candidate_id: string
  answer: string
  head_id: string | null
  error: string | null
  usage?: { total_tokens?: number } | null
}

export interface Turn extends RecordInfo {
  answers: Record<string, string>
  head_id?: string | null
  error?: string
  tokens?: number
}
