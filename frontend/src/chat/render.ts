import MarkdownIt from 'markdown-it'
import DOMPurify from 'dompurify'
import katex from 'katex'
import 'katex/dist/katex.min.css'
import hljs from 'highlight.js/lib/common'

const md = new MarkdownIt({ html: false, breaks: true, linkify: false })
const escape = md.utils.escapeHtml
// 用户的 Markdown 不能主动请求图片，应用自己的附件和作品使用独立授权组件。
md.renderer.rules.image = (tokens, i) => escape(tokens[i].content)
md.validateLink = href => /^https:\/\/[^\s/\\]+(?:\/|$)/i.test(href)
md.renderer.rules.link_open = (tokens, i, options, _env, renderer) => {
  tokens[i].attrSet('rel', 'noopener noreferrer')
  return renderer.renderToken(tokens, i, options)
}
md.inline.ruler.before('escape', 'math', (state, silent) => {
  const start = state.pos
  const delimiter = ['$$', '$', '\\(', '\\['].find(mark => state.src.startsWith(mark, start))
  if (!delimiter) return false
  const close = delimiter === '\\(' ? '\\)' : delimiter === '\\[' ? '\\]' : delimiter
  const end = state.src.indexOf(close, start + delimiter.length)
  if (end <= start + delimiter.length || end - start > 4096) return false
  if (!silent) {
    const token = state.push('math', '', 0)
    token.content = state.src.slice(start + delimiter.length, end)
    token.block = delimiter === '$$' || delimiter === '\\['
  }
  state.pos = end + close.length
  return true
})
md.renderer.rules.math = (tokens, i) => katex.renderToString(tokens[i].content, {
  trust: false, throwOnError: false, output: 'html', maxSize: 20, maxExpand: 500, displayMode: tokens[i].block,
})

const extensions: Record<string, string> = {
  python: 'py', py: 'py', javascript: 'js', js: 'js', typescript: 'ts', ts: 'ts', java: 'java',
  sql: 'sql', css: 'css', html: 'html', json: 'json', c: 'c', cpp: 'cpp', csharp: 'cs', go: 'go',
  rust: 'rs', yaml: 'yaml', xml: 'xml', bash: 'sh', shell: 'sh', markdown: 'md', vue: 'vue',
}
export function fileName(language: string) {
  return 'snippet.' + (Object.hasOwn(extensions, language) ? extensions[language] : 'txt')
}
export function highlight(code: string, language: string) {
  const html = code.length <= 100000 && hljs.getLanguage(language)
    ? hljs.highlight(code, { language, ignoreIllegals: true }).value : escape(code)
  return DOMPurify.sanitize(html, { ALLOWED_TAGS: ['span'], ALLOWED_ATTR: ['class'] })
}

let sequence = 0
async function flowchart(code: string) {
  // 限制为纯文本流程图，禁配置指令、资源、样式和点击事件，在交给图形库前拦截。
  if (code.length > 8000 || !/^\s*(flowchart|graph)\s+(TD|TB|BT|RL|LR)\b/.test(code) ||
      /[<@%&\\`]|\b(?:click|style|classDef|linkStyle|href|image|url|javascript|data)\b|:\/\//i.test(code)) return ''
  try {
    const { default: mermaid } = await import('mermaid')
    mermaid.initialize({ startOnLoad: false, securityLevel: 'strict', imageLabels: false, suppressErrorRendering: true })
    const { svg } = await mermaid.render(`flow-${++sequence}`, code)
    return DOMPurify.sanitize(svg, { USE_PROFILES: { svg: true },
      FORBID_TAGS: ['style', 'foreignObject', 'image', 'use', 'a', 'animate', 'set'],
      FORBID_ATTR: ['style', 'href', 'xlink:href', 'src'] })
  } catch { return '' }
}

type Container = 'ol'|'ul'|'li'|'blockquote'
export type Block = { html: string } | { code: string; language: string } |
  { tag: Container; start?: number; children: Block[] }

export async function renderBlocks(text: string): Promise<Block[]> {
  const tokens = md.parse(text, {})
  const blocks: Block[] = []
  // 列表、引用必须保留成对的外层标签，不能在围栏处拆成两段不完整 HTML。
  const stack = [blocks]
  let start = 0
  const current = () => stack[stack.length - 1]
  const flush = (to: number) => {
    if (start === to) return
    const html = md.renderer.render(tokens.slice(start, to), md.options, {})
    current().push({ html: DOMPurify.sanitize(html, { USE_PROFILES: { html: true, svg: true },
      FORBID_TAGS: ['style', 'img', 'image', 'iframe', 'object', 'embed', 'form', 'input', 'foreignObject'],
      FORBID_ATTR: ['src', 'srcset', 'xlink:href'] }) })
  }
  for (const [i, token] of tokens.entries()) {
    const tag = token.tag
    if (tag === 'ol' || tag === 'ul' || tag === 'li' || tag === 'blockquote') {
      flush(i)
      if (token.nesting === 1) {
        const children: Block[] = []
        const first = token.attrGet('start')
        current().push({tag, children, start:first === null ? undefined : Number(first)})
        stack.push(children)
      } else stack.pop()
    } else if (token.type === 'fence' || token.type === 'code_block') {
      flush(i)
      const language = token.info.trim().split(/\s+/)[0].toLowerCase()
      const diagram = language === 'mermaid' && await flowchart(token.content)
      current().push(diagram ? { html: diagram } : { code: token.content, language })
    } else continue
    start = i + 1
  }
  flush(tokens.length)
  return blocks
}

function asHtml(block: Block): string {
  if ('html' in block) return block.html
  if ('code' in block) return `<pre><code>${highlight(block.code,block.language)}</code></pre>`
  const attr = block.start === undefined ? '' : ` start="${block.start}"`
  return `<${block.tag}${attr}>${block.children.map(asHtml).join('')}</${block.tag}>`
}
export async function renderMessage(text: string, complete: boolean): Promise<string> {
  if (!complete) return escape(text)
  return (await renderBlocks(text)).map(asHtml).join('')
}
