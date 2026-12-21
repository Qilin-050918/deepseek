import {mount,flushPromises,enableAutoUnmount} from '@vue/test-utils'
import {createPinia} from 'pinia'
import {createMemoryHistory} from 'vue-router'
import {afterEach,expect,test} from 'vitest'
import App from '../src/App.vue'
import {api} from '../src/api'
import {useSession} from '../src/auth/session'
import {createAppRouter} from '../src/router'

enableAutoUnmount(afterEach)
afterEach(()=>{localStorage.clear(); sessionStorage.clear()})
async function open(){
  const pinia=createPinia(), calls:unknown[]=[]
  useSession(pinia).user={id:'u',username:'甲'}
  api.defaults.adapter=async config=>{
    let data:unknown={models:[],items:[],status:'ok'}
    if(config.url==='/models') data={models:[{alias:'local',enabled:true,efforts:['auto']}]}
    if(config.url==='/models/resolve') data={answer:'local',router:'tiny',alternate_router:'fallback'}
    if(config.url==='/conversations' && config.method==='post'){
      calls.push(JSON.parse(config.data))
      data={id:'c',mode:'multi'}
    }
    if(config.url==='/conversations/c/history') data={id:'c',mode:'multi',head_id:'v',turns:[{
      id:'r',status:'completed',head_id:'v',chat_id:'c',answer:'答',candidate_id:'a',input:{text:'问',models:['local'],request_id:'q'}
    }]}
    if(config.url==='/conversations/c/fork'){calls.push(JSON.parse(config.data));data={id:'b'}}
    if(config.url==='/conversations/b/history')data={id:'b',mode:'single',head_id:null,turns:[]}
    return {config,data,status:200,headers:{},statusText:'OK'}
  }
  const router=createAppRouter(createMemoryHistory(),pinia)
  await router.push('/')
  const view=mount(App,{global:{plugins:[pinia,router]}})
  await flushPromises()
  return {view,calls}
}
test('t25_01 模式只对新会话生效，刷新后只能通过分支改模式',async()=>{
  const {view,calls}=await open()
  const mode=view.get('[aria-label="新会话模式"]')
  expect((mode.element as HTMLSelectElement).value).toBe('single')
  await mode.setValue('multi')
  await view.get('[aria-label="新建对话"]').trigger('click')
  await flushPromises()
  expect(calls).toEqual([{mode:'multi'}])
  expect(view.get('[aria-label="当前模式"]').text()).toBe('多智能体')
  await mode.setValue('single')
  expect(view.get('[aria-label="当前模式"]').text()).toBe('多智能体')
  view.unmount()
  const next=await open()
  expect(next.view.get('[aria-label="当前模式"]').text()).toBe('多智能体')
  await next.view.get('[aria-label="分支模式"]').setValue('single')
  await next.view.get('[aria-label="从此处分支"]').trigger('click')
  await flushPromises()
  expect(next.calls).toEqual([{mode:'single',at_id:'v',edit:false}])
  expect(next.view.get('[aria-label="当前模式"]').text()).toBe('单智能体')
})

test('多图预检不显示未实际参与的单图工具决策模型',async()=>{
  const {view}=await open()
  await view.get('[aria-label="新会话模式"]').setValue('multi')
  await view.get('[aria-controls="model-notice"]').trigger('click')
  await view.get('[aria-label="确认并预检"]').trigger('click')
  await flushPromises()
  expect(view.get('.model-note').text()).toContain('local')
  expect(view.get('.model-note').text()).not.toContain('tiny')
})
