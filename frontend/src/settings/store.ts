import { computed, onUnmounted, ref } from 'vue'
import { api, requestHeaders, type Effort } from '../api'

export interface Options {
  theme: 'system'|'dark'|'light'; accent:'blue'|'teal'|'purple'; font_size:number; width:number
  layout:'bubble'|'document'; code_theme:'dark'|'light'; shortcut:'enter'|'ctrl-enter'
  auto_scroll:boolean; trace_open:boolean; default_model:string; effort:Effort
}
export function usePreferences(owner: string) {
  const prefs = ref<Options>({theme:'system', accent:'blue', font_size:16, width:736, layout:'bubble',
    code_theme:'dark', shortcut:'ctrl-enter', auto_scroll:true, trace_open:false, default_model:'', effort:'auto'})
  const scheme = window.matchMedia?.('(prefers-color-scheme: dark)')
  const dark = ref(scheme?.matches ?? false)
  const change = (event: MediaQueryListEvent) => { dark.value = event.matches }
  scheme?.addEventListener('change', change)
  onUnmounted(() => scheme?.removeEventListener('change',change))
  const theme = computed(() => prefs.value.theme === 'system' ? (dark.value ? 'dark':'light') : prefs.value.theme)
  const headers = { 'X-Workspace-User':owner }
  const warning = ref('')
  async function hydrate() {
    try {
      const {data} = await api.get<Options>('/preferences',{headers})
      if (data?.theme) prefs.value = data
    } catch { warning.value = '偏好未加载，暂用默认设置' }
  }
  async function save(next: Options) {
    const patch = Object.fromEntries(Object.entries(next).filter(([k,v]) => prefs.value[k as keyof Options] !== v))
    const {data} = await api.patch<Options>('/preferences',patch,{headers:{...headers,...await requestHeaders()}})
    prefs.value = data
    warning.value = ''
  }
  return {prefs,theme,hydrate,save,warning}
}
