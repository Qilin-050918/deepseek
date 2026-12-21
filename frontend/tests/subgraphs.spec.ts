import { mount } from '@vue/test-utils'
import { expect, test } from 'vitest'
import TracePanel from '../src/runs/TracePanel.vue'
import type { Turn, RunEvent } from '../src/runs/types'

test('t26_09 交错任务按编号折叠，工具、用量和引用不串位',async()=>{
  const trace:RunEvent[]=[]
  const record=(type:string, data:Record<string,unknown>)=>trace.push({type,data,seq:trace.length+1,run_id:'r',candidate_id:'a'})
  const node=(id:string,role:string)=>({task_id:id,role,node:'specialist'})
  record('node.started',node('docs','document'))
  record('node.started',node('web','search'))
  record('tool.started',{task_id:'web',tool:'search_public',summary:'Python'})
  record('tool.completed',{task_id:'web',tool:'search_public',count:1,elapsed_ms:12})
  record('node.completed',{...node('web','search'),elapsed_ms:23,total_tokens:18})
  record('node.completed',{...node('docs','document'),elapsed_ms:47,total_tokens:16})
  record('node.started',node('summary','chat'))
  record('node.failed',{...node('summary','chat'),skipped:true,message:'依赖任务未完成'})
  record('citation',{task_id:'web',id:1,title:'公开文档',url:'https://example.org/a'})
  record('node.completed',{node:'summary',generations_used:4,tools_used:1,elapsed_ms:24})
  const turn:Turn={id:'r',answers:{a:'答'},input:{models:['m'],request_id:'q',text:'问',confirmed:true,parent_id:null,effort:'auto'},status:'completed',trace}
  const page=mount(TracePanel,{props:{turn}})
  const cards=page.findAll('[data-task]')
  expect(cards.map(c=>c.attributes('data-task'))).toEqual(['docs','web','summary'])
  expect(cards[0].text()).toContain('47 ms')
  expect(cards[0].text()).not.toContain('公开文档')
  await cards[0].get('button').trigger('click')
  expect(cards[0].get('button').attributes('aria-expanded')).toBe('false')
  expect(cards[1].get('button').attributes('aria-expanded')).toBe('true')
  for(const label of ['Python','23 ms','公开文档','18']) expect(cards[1].text()).toContain(label)
  expect(cards[2].text()).toContain('已跳过')
  expect(page.text()).toContain('4 / 12')
  expect(page.text()).toContain('1 / 6')
})
