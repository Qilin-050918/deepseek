import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import { createAppRouter } from './router'
import './theme.scss'

const pinia = createPinia()
createApp(App).use(pinia).use(createAppRouter(undefined, pinia)).mount('#app')
