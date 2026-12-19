import { createRouter, createWebHistory } from 'vue-router'
import type { Pinia } from 'pinia'
import { useSession } from './auth/session'
import Login from './auth/Login.vue'
import Workspace from './chat/Workspace.vue'

export function createAppRouter(history = createWebHistory(), pinia: Pinia) {
  const router = createRouter({ history, routes: [
    { path: '/', component: Workspace },
    { path: '/login', component: Login },
  ] })
  const session = useSession(pinia)
  router.beforeEach(async to => {
    if (to.path === '/login') return session.user ? '/' : true
    if (!session.user && !await session.restore()) return '/login'
  })
  return router
}
