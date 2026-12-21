import type { Snapshot } from '../runs/types'

export type Mode = 'single' | 'multi'

export interface ChatItem {
  mode?: Mode
  id: string
  title: string
  created_at: string
  pinned: boolean
  favorite: boolean
  archived: boolean
  folder: string | null
  model_alias?: string | null
}

export interface History { mode?: Mode; effort?: import('../api').Effort | null; id: string; kb_id?: string | null; head_id: string | null; turns: Snapshot[]; model_alias?: string | null }

function localDay(d: Date) {
  return Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86400000
}

export function groups(chats: ChatItem[], now = new Date()) {
  const buckets = ['已置顶', '今天', '昨天', '最近 7 天', '更早'].map(label => ({ label, items: [] as ChatItem[] }))
  for (const chat of chats) {
    const days = localDay(now) - localDay(new Date(chat.created_at))
    const index = chat.pinned ? 0 : days <= 0 ? 1 : days === 1 ? 2 : days < 7 ? 3 : 4
    buckets[index].items.push(chat)
  }
  return buckets.filter(b => b.items.length)
}

export async function restoreLast(id: string | null, load: (id: string) => Promise<History>) {
  if (!id) return null
  try {
    return await load(id)
  } catch (cause) {
    if ((cause as { response?: { status?: number } }).response?.status === 404) return null
    throw cause
  }
}
