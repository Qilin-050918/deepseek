import { mount } from '@vue/test-utils'
import { expect, test } from 'vitest'
import Compare from '../src/chat/Compare.vue'
import { canContinue, compareReady, type Turn } from '../src/runs/types'

test('t23_01 未确认双路或重复模型不能发送',()=>{
  expect(compareReady('a','b',false)).toBe(false)
  expect(compareReady('a','a',true)).toBe(false)
  expect(compareReady('a','b',true)).toBe(true)
})
test('t23_05 部分成功等待明确采用',async()=>{
  const turn: Turn={id:'run',status:'completed',input:{request_id:'r',parent_id:null,text:'问',models:['a','b'],effort:'auto',confirmed:true},
    answers:{a:'',b:'完整答案'}, candidates:[{id:'a',alias:'a',status:'failed',answer:''},{id:'b',alias:'b',answer:'完整答案',status:'completed',usage:{total_tokens:18}}]}
  expect(canContinue(turn)).toBe(false)
  const page=mount(Compare,{props:{turn,busy:false}})
  expect(page.text()).toContain('完整答案')
  expect(page.text()).toContain('18')
  expect(page.findAll('[aria-label^="采用"]')).toHaveLength(1)
  await page.get('[aria-label="采用 b"]').trigger('click')
  expect(page.emitted('adopt')![0]).toEqual(['b'])
  expect(canContinue({...turn,adopted_id:'b'})).toBe(true)
})
