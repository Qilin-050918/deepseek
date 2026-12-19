<script setup lang="ts">
import { onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import { api } from './api'
import { useSession } from './auth/session'

const router = useRouter()
const session = useSession()
const interceptor = api.interceptors.response.use(undefined, async error => {
  if (error.response?.status === 401 && session.user) {
    session.clear()
    await router.replace('/login')
  }
  throw error
})
onUnmounted(() => api.interceptors.response.eject(interceptor))
</script>

<template>
  <RouterView />
</template>
