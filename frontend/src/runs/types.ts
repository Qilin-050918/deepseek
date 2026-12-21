import type { Effort } from '../api'

export interface Drawing {
  text: string
  models: string[]
  output: 'image'
  image_confirmed: true
  image_size?: string
}

export interface RunInput {
  output?: 'text' | 'image'
  image_confirmed?: boolean
  image_size?: string
  request_id: string
  parent_id: string | null
  compare_confirmed?: boolean
  continue_id?: string
  regenerate_id?: string
  attachment_ids?: string[]
  vision_confirmed?: boolean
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
    alias?: string; warning?: string; unfinished?: Status
    task_id?: string; role?: string; depends_on?: string[]; skipped?: boolean
    generations_used?: number; tools_used?: number
    node?: string; model?: string; tool?: string; summary?: string; count?: number; elapsed_ms?: number
    image_id?: string; simulated?: boolean
    id?: number; title?: string; url?: string; file_id?: string; locator?: string
  }
}

export type Status = 'running' | 'completed' | 'cancelled' | 'failed' | 'interrupted'

export interface Feedback { reaction:'up'|'down'|null; favorite:boolean }
export interface Candidate {
  id: string; alias: string; status: Status; answer: string; effort?: Effort; elapsed_ms?: number
  trace?: RunEvent[]; usage?: {total_tokens?: number} | null
}
export function canContinue(turn?: RecordInfo) {
  return !(turn?.status === 'completed' && turn.candidates && !turn.adopted_id)
}
export function compareReady(first: string, second: string, confirmed: boolean) {
  return !!first && !!second && first !== second && confirmed
}
export function sideTurn(turn: Turn, side: Candidate): Turn {
  return { ...turn, candidates: undefined, input: {...turn.input, models:[side.alias]},
    answers:{[side.id]:side.answer}, status:side.status, effort:side.effort, tokens:side.usage?.total_tokens,
    trace:side.trace, head_id:turn.adopted_id === side.id ? turn.head_id : null }
}
interface RecordInfo {
  candidates?: Candidate[]
  adopted_id?: string
  feedback?: Feedback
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
