import type { Mode } from '../chat/catalog'
import { defineStore } from 'pinia'
import { ref } from 'vue'
import { api, post } from '../api'

interface User { id: string; username: string }

export const useSession = defineStore('session', () => {
  const user = ref<User | null>(null)
  const chats = ref<{ id: string }[]>([])

  function clear() {
    user.value = null
    chats.value = []
  }

  async function logout() {
    await post('/auth/logout')
    clear()
  }

  async function createChat(mode: Mode = 'single') {
    const owner = user.value
    const chat = await post<{ id: string }>('/conversations', {mode}, owner?.id)
    if (owner && owner === user.value) chats.value.unshift(chat)
  }

  async function restore(): Promise<boolean> {
    try {
      const { data } = await api.get<User>('/auth/me')
      if (!data?.id || !data.username) return false
      user.value = data
      return true
    } catch {
      user.value = null
      return false
    }
  }

  async function login(username: string, password: string) {
    user.value = await post<User>('/auth/login', { username, password })
  }

  return { user, chats, restore, login, logout, clear, createChat }
})
