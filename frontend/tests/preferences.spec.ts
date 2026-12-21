import { mount, flushPromises, enableAutoUnmount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import { createMemoryHistory } from 'vue-router'
import { afterEach, expect, test, vi } from 'vitest'
import { api } from '../src/api'
import { createAppRouter } from '../src/router'
import { useSession } from '../src/auth/session'
import App from '../src/App.vue'
import Composer from '../src/chat/Composer.vue'
import Transcript from '../src/chat/Transcript.vue'
import type {Turn} from '../src/runs/types'

enableAutoUnmount(afterEach)
afterEach(()=>{ vi.unstubAllGlobals(); localStorage.clear(); sessionStorage.clear() })
const prefs={ theme:'system',accent:'teal',font_size:18,width:920,layout:'document',code_theme:'light',shortcut:'enter',
  auto_scroll:false,trace_open:true,default_model:'b',effort:'high' }
async function open(theme='system', chat=false){
  vi.stubGlobal('innerWidth',1440)
  const media=new EventTarget()
  vi.stubGlobal('matchMedia',()=>Object.assign(media,{matches:false}))
  const pinia=createPinia()
  useSession(pinia).user={id:'u',username:'甲'}
  if(chat) localStorage.setItem('last-chat:u','c')
  api.defaults.adapter=async config=>{
    const data=config.url==='/preferences'?{...prefs,theme}:config.url==='/models'?{models:['a','b'].map(alias=>({alias,enabled:true,efforts:['auto','high','low']}))}:
      config.url?.endsWith('/history')?{id:'c',turns:[],head_id:null,model_alias:'a',effort:'low'}:{items:[],status:'ok'}
    return {config,data,status:200,statusText:'OK',headers:{}}
  }
  const router=createAppRouter(createMemoryHistory(),pinia)
  await router.push('/')
  const view=mount(App,{global:{plugins:[pinia,router]}})
  await flushPromises()
  return {view,media}
}
test.each(['light','dark','system'])('t24_02 系统改变 %s',async theme=>{
  const {media,view}=await open(theme)
  const root=view.get('.workspace')
  expect(root.attributes('data-theme')).toBe(theme==='dark'?'dark':'light')
  media.dispatchEvent(Object.assign(new Event('change'),{matches:true}))
  await flushPromises()
  expect(root.attributes('data-theme')).toBe(theme==='light'?'light':'dark')
})
test('t24_03_08 从服务端恢复外观和面板',async()=>{
  const {view}=await open()
  const root=view.get('.workspace')
  expect(root.attributes('data-layout')).toBe('document')
  expect(root.attributes('data-code')).toBe('light')
  expect(root.attributes('data-accent')).toBe('teal')
  expect(root.attributes('style')).toContain('920px')
  expect(root.attributes('style')).toContain('18px')
  expect(view.find('#trace').exists()).toBe(true)
})
test.each(['enter','ctrl-enter'] as const)('t24_04_05 输入法选词、换行与 %s 发送',async shortcut=>{
  const view=mount(Composer,{props:{shortcut,modelValue:'测试',ready:true,running:false,canStop:false,stopping:false,userId:'u',chatId:'c'}})
  const input=view.get('textarea')
  const ctrlKey=shortcut==='ctrl-enter'
  await input.trigger('compositionstart')
  await input.trigger('keydown',{key:'Enter',ctrlKey})
  await input.trigger('compositionend')
  await input.trigger('keydown',{key:'Enter',ctrlKey:!ctrlKey})
  expect(view.emitted('send')).toBeUndefined()
  await input.trigger('keydown',{key:'Enter',ctrlKey})
  expect(view.emitted('send')).toHaveLength(1)
})
test('t24_06 上滚暂停，回底恢复',async()=>{
  const turn:Turn={id:'r',input:{text:'问',models:['a'],effort:'auto',confirmed:true,parent_id:null,request_id:'id'},status:'running',answers:{a:'1'}}
  const view=mount(Transcript,{props:{turns:[turn],canRetry:false,busy:true,temporary:false}})
  const log=view.get('.transcript'), el=log.element as HTMLElement
  Object.defineProperties(el,{scrollHeight:{value:1000},clientHeight:{value:300}})
  el.scrollTop=150; await log.trigger('scroll')
  await view.setProps({turns:[{...turn,answers:{a:'12'}}]})
  expect(el.scrollTop).toBe(150)
  el.scrollTop=700; await log.trigger('scroll')
  await view.setProps({turns:[{...turn,answers:{a:'123'}}]})
  expect(el.scrollTop).toBe(1000)
})
test.each([true,false])('t24_07 绑定覆盖默认 %s',async chat=>{
  const {view}=await open('light',chat)
  const value=(name:string)=>(view.get(`[aria-label="${name}"]`).element as HTMLSelectElement).value
  expect([value('选择模型'),value('思考强度')]).toEqual(chat?['a','low']:['b','high'])
})
