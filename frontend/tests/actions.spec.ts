import { mount, flushPromises } from '@vue/test-utils'
import { afterEach, expect, test, vi } from 'vitest'
import Transcript from '../src/chat/Transcript.vue'
import type { Turn } from '../src/runs/types'
import { speakLocal, stopSpeech } from '../src/chat/speech'
import { confirmRemoval } from '../src/chat/removal'

const turn: Turn = { id:'old', status:'completed', answers:{ a:'你好' }, head_id:'v1',
  input:{text:'问候',request_id:'q',parent_id:null,confirmed:true,effort:'auto',models:['local']},
  trace:[{run_id:'old',candidate_id:'a',seq:1,type:'tool.started',data:{summary:'调试'}}] }
const view = () => mount(Transcript,{props:{turns:[turn],canRetry:true,temporary:false,busy:false}})
afterEach(() => { stopSpeech(); vi.unstubAllGlobals(); vi.restoreAllMocks() })

test('t22_01 复制正文不包含执行记录',async()=>{
  const writeText = vi.fn()
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText}})
  const page=view()
  await page.get('[aria-label="复制回答"]').trigger('click')
  await page.get('[aria-label="复制问题"]').trigger('click')
  expect(writeText.mock.calls).toEqual([['你好'],['问候']])
})
test('t22_06 查看旧版详情',async()=>{
  const page=view()
  await page.get('[aria-label="执行详情"]').trigger('click')
  expect((page.emitted('details')![0][0] as Turn).trace![0].run_id).toBe('old')
})
test('t22_07 取消删除只有预览',async()=>{
  vi.spyOn(window,'confirm').mockReturnValue(false)
  const submit = vi.fn().mockResolvedValue({affected_ids:['v1']})
  await confirmRemoval('v1', submit)
  expect(submit.mock.calls).toEqual([[{at_id:'v1'}]])
})
function voices(localService:boolean){
  const synth={getVoices:()=>[{lang:'zh-CN',localService}],speak:vi.fn(),cancel:vi.fn()}
  vi.stubGlobal('speechSynthesis',synth)
  vi.stubGlobal('SpeechSynthesisUtterance',class {constructor(public text:string){}})
  return synth
}
test('t22_08 关闭消息时停止本机朗读', async()=>{
  const synth=voices(true), page=view()
  await page.get('[aria-label="朗读"]').trigger('click')
  expect(synth.speak.mock.calls[0][0].voice.localService).toBe(true)
  await page.setProps({turns:[]}); await flushPromises()
  expect(synth.cancel).toHaveBeenCalledTimes(1)
})
test('t22_09 拒用在线语音',()=>{
  const synth=voices(false)
  expect(speakLocal('你好')).toBe(false)
  expect(synth.speak).not.toHaveBeenCalled()
})

test('进入消息区提前读取语音列表，不提交正文',()=>{
  const synth=voices(false)
  const load=vi.spyOn(synth,'getVoices')
  const page=view()
  expect(load).toHaveBeenCalledTimes(1)
  expect(synth.speak).not.toHaveBeenCalled()
  page.unmount()
})

test('用户停止后迟到的 interrupted 不能误报播放失败',async()=>{
  const synth=voices(true), page=view()
  await page.get('[aria-label="朗读"]').trigger('click')
  const spoken=synth.speak.mock.calls[0][0]
  await page.get('[aria-label="停止朗读"]').trigger('click')
  spoken.onerror({error:'interrupted'})
  await flushPromises()
  expect(page.text()).not.toContain('朗读失败')
  expect(page.find('[aria-label="朗读"]').exists()).toBe(true)
  page.unmount()
})
