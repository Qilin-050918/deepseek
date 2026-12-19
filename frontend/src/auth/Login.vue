<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { errorMessage, post } from '../api'
import { useSession } from './session'

const router = useRouter()
const session = useSession()
const registering = ref(false)
const username = ref('')
const password = ref('')
const confirm = ref('')
const pending = ref(false)
const error = ref('')
const notice = ref('')

function switchMode() {
  registering.value = !registering.value
  password.value = confirm.value = error.value = notice.value = ''
}

async function submit() {
  if (pending.value) return
  error.value = notice.value = ''
  if (registering.value && password.value !== confirm.value) {
    error.value = '两次密码不一致'
    return
  }
  pending.value = true
  try {
    if (registering.value) {
      await post('/auth/register', { username: username.value, password: password.value })
      switchMode()
      notice.value = '注册成功，请输入密码登录'
    } else {
      await session.login(username.value, password.value)
      await router.replace('/')
    }
  } catch (cause) {
    error.value = errorMessage(cause)
  } finally {
    pending.value = false
  }
}
</script>

<template>
  <main class="auth-page">
    <section class="auth-card">
      <div class="scene" aria-hidden="true">
        <svg viewBox="0 0 340 360">
          <circle cx="200" cy="117" r="65" fill="#fff2ca" />
          <path d="M0 198Q76 180 170 201T340 185V360H0Z" fill="#a8d9ff" />
          <path d="M0 240Q74 258 190 231T340 235V360H0Z" fill="#639fff" />
          <path d="M0 280Q90 250 180 275T340 266V360H0Z" fill="#3966e8" />
          <path d="M71 172 151 66 135 169Z" fill="white" />
          <path d="m162 75 61 86-75 8Z" fill="#548dff" />
          <path d="M55 181 249 169 210 220H108Z" fill="#274bd8" />
          <path d="M55 181 249 169 146 197Z" fill="#72b6ff" />
          <path d="M48 64q9-1 14 6 3-8 12-8m3-15q5 0 8 4 2-5 8-5" fill="none" stroke="#628fd9" stroke-width="3" stroke-linecap="round" />
          <path d="M37 217h42m-13 18h58m86-5h64m-22-18h44" fill="none" stroke="white" stroke-width="3" stroke-linecap="round" />
        </svg>
        <strong>知舟</strong>
      </div>
      <form @submit.prevent="submit">
        <h1>{{ registering ? '创建账号' : '登录知舟' }}</h1>
        <label>用户名
          <input v-model.trim="username" name="username" autocomplete="username" placeholder="2–32 个字符" minlength="2" maxlength="32" required />
        </label>
        <label>密码
          <input v-model="password" name="password" type="password" :autocomplete="registering ? 'new-password' : 'current-password'" placeholder="8–128 个字符" minlength="8" maxlength="128" required />
        </label>
        <label v-if="registering">确认密码
          <input v-model="confirm" name="confirm" type="password" autocomplete="new-password" placeholder="再输入一次密码" required />
        </label>
        <p v-if="error" role="alert">{{ error }}</p>
        <p v-if="notice" role="status">{{ notice }}</p>
        <button type="submit" :disabled="pending">{{ pending ? '提交中…' : registering ? '注册' : '登录' }}</button>
        <button type="button" :disabled="pending" @click="switchMode">
          {{ registering ? '已有账号？去登录' : '还没有账号？注册' }}
        </button>
      </form>
    </section>
  </main>
</template>

<style scoped lang="scss">
.auth-page {
  min-height: 100dvh;
  min-width: 760px;
  background: #f3f7ff;
  display: grid;
  place-items: center;
  padding: 32px;
}
.auth-card {
  width: min(840px, 100%);
  display: grid;
  grid-template-columns: 44% 1fr;
  background: white;
  box-shadow: 0 14px 58px #1c427d14;
  border-radius: 24px;
  overflow: hidden;
}
.scene {
  position: relative;
  background: linear-gradient(#badfff, #eef9ff 65%);
  min-height: 492px;
  svg { position: absolute; bottom: 0; width: 100%; }
  strong { position: absolute; top: 32px; left: 36px; font-size: 25px; letter-spacing: 3px; color: #204595; }
}
form {
  padding: 44px 14%;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 17px;
  h1 { margin: 0 0 6px; font-size: 26px; }
  label { font-size: 14px; font-weight: 600; }
  input {
    display: block;
    width: 100%;
    border-radius: 10px;
    border: 1px solid #d6ddea;
    padding: 12px;
    margin-top: 6px;
    font: inherit;
    font-weight: 400;
    font-size: 15px;
    &:focus { outline: 2px solid #9db9ff; }
  }
  p { margin: 0; font-size: 14px; color: #18714a; }
  [role='alert'] { color: #b72f38; }
  button { color: #365fee; font-size: 14px; }
  [type='submit'] { color: white; background: #365fee; padding: 11px; font-size: 16px; }
  [type='submit']:hover:not(:disabled) { background: #284ed3; }
  button:disabled { cursor: wait; opacity: .65; }
}
</style>
