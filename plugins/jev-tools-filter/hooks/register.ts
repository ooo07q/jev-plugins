import type { Register } from 'claude-code'

// Hidden means: out of the context, still callable. A skill keeps its name, a tool server keeps one line and is
// found by ToolSearch. Nothing already sent is ever changed: what a later prompt needs is added after it.
const DEFER = ['Artifact', 'Workflow', 'ScheduleWakeup', 'ReportFindings', 'SendFeedback', 'ListAgents']
const SKILL_AT = 0.2
const SERVER_AT = 0.2
const SERVER_TOOLS = 20 // a smaller server's names cost less than a wrong guess

type Item = { id: string; text: string; show: string; at: number }
type Pool = { hidden: Item[]; request: string; recent: string[]; reply: string; off: boolean }

const pool: Pool = { hidden: [], request: '', recent: [], reply: '', off: false }
const answers = new Map<string, string>() // a listing asked about twice gets the same words twice
const heavy: Item[] = [
  { id: 'tool:Artifact', at: 0.1, // the hint is one line, so it is shown on a faint chance
     text: 'Artifact: publish an HTML page, report, dashboard or app as a private web page on claude.ai with a link to share, or read, list and update published artifacts (claude.ai/artifact links).', show: 'Artifact (publish or update a web page on claude.ai): load it with ToolSearch "select:Artifact".' },
]

// $.fs reads `~` as a folder of the project, so the home is spelled out; without one nothing is written.
async function home($: any): Promise<string | undefined> {
  const h = await $.env.get('HOME')
  return typeof h === 'string' && h.startsWith('/') ? `${h}/.claude/jev-tools-filter` : undefined
}

async function isOff($: any): Promise<boolean> {
  const h = await home($)
  return h === undefined || (await $.fs.exists(`${h}/off`))
}

// Kept per session, so that a resumed conversation is sent the same words (its prompt cache stays valid).
async function save($: any): Promise<void> {
  if ((await home($)) === undefined) return
  try {
    await $.fs.write(`${await home($)}/sessions/${await $.session.id()}.json`, JSON.stringify({ hidden: pool.hidden, answers: [...answers] }))
  } catch {}
}

async function load($: any): Promise<void> {
  try {
    const was = JSON.parse(await $.fs.read(`${await home($)}/sessions/${await $.session.id()}.json`))
    pool.hidden = was.hidden
    for (const [k, v] of was.answers) answers.set(k, v)
  } catch {}
}

async function judge($: any, items: Item[], where: string): Promise<Record<string, number> | undefined> {
  if (pool.off || !pool.request || items.length === 0) return undefined
  try {
    const ran = await $.process.run(['/usr/bin/python3', `${$.plugin.root}/scripts/judge.py`, where, await $.session.id()], {
      timeoutMs: 9000,
      stdin: JSON.stringify({ request: pool.request, recent: pool.recent, reply: pool.reply, cwd: await $.session.cwd(), items: items.map(i => ({ id: i.id, text: i.text, at: i.at })) }),
    })
    const got = JSON.parse(ran.stdout)
    return got.scores
  } catch {
    return undefined
  }
}

function skills(text: string): Item[] {
  const out: Item[] = []
  for (const line of text.split('\n')) {
    const m = /^- ([\w:.-]+): (.*)$/.exec(line)
    if (m) out.push({ id: `skill:${m[1]}`, text: `${m[1]}: ${m[2]}`, show: line, at: SKILL_AT })
    else if (out.length > 0) {
      const last = out[out.length - 1]!
      last.text += `\n${line}`
      last.show += `\n${line}`
    }
  }
  return out
}

// A capability the request names is shown whatever Jev says.
function named(i: Item): boolean {
  const full = i.id.slice(i.id.indexOf(':') + 1)
  const short = full.split(':').pop()!
  return [full, short].some(n => n.length >= 4 && new RegExp(`(^|[^A-Za-z0-9_-])${n.replace(/[^\w-]/g, '\\$&')}(?![A-Za-z0-9_-])`, 'i').test(pool.request))
}

function needed(i: Item, s: Record<string, number>): boolean {
  return (s[i.id] ?? 1) >= i.at || named(i)
}

function settled(items: Item[]): Record<string, number> {
  return Object.fromEntries(items.map(i => [i.id, pool.hidden.some(h => h.id === i.id) ? 0 : 1]))
}

async function listing($: any, text: string, agent: boolean): Promise<string> {
  // a skill that says only a marked line may invoke it is never Jev's to suggest
  const all = skills(text)
  const items = all.filter(i => !/Invoke only when a/.test(i.text))
  const quiet = all.filter(i => !items.includes(i))
  if (items.length < 6) return text
  const s = agent ? settled(items) : await judge($, items, 'skills')
  if (s === undefined || (agent && items.every(i => s[i.id] === 1))) return text
  const keep = items.filter(i => needed(i, s))
  const rest = items.filter(i => !keep.includes(i))
  pool.hidden = pool.hidden.filter(h => !items.some(i => i.id === h.id)).concat(rest)
  const head = text.slice(0, Math.max(0, text.indexOf(all[0]!.show)))
  return head + keep.map(i => i.show).join('\n') + '\n\nMore skills, by name only to save context. Each is available: when the name fits the work, call Skill with it and its instructions load.\n' + [...rest, ...quiet].map(i => i.id.slice(6)).join(', ')
}

async function deferred($: any, text: string, agent: boolean): Promise<string> {
  const by = new Map<string, string[]>()
  for (const l of text.split('\n')) {
    const m = /^mcp__(.+?)__(\S+)$/.exec(l)
    if (m) by.set(m[1]!, [...(by.get(m[1]!) ?? []), m[2]!])
  }
  const items: Item[] = [...by].filter(([, t]) => t.length >= SERVER_TOOLS).map(([s, t]) => {
    const step = Math.max(1, Math.floor(t.length / 25))
    const some = t.filter((_, i) => i % step === 0).slice(0, 25).join(', ')
    return { id: `mcp:${s}`, at: SERVER_AT, text: `Tool server "${s}" with ${t.length} tools, such as: ${some}`, show: `The tool server "${s}" (${t.length} tools): find its tools with ToolSearch, "+${s} <what you need>".` }
  })
  const s = agent ? settled(items) : await judge($, items, 'servers')
  if (s === undefined) return text
  const rest = items.filter(i => !needed(i, s))
  pool.hidden = pool.hidden.filter(h => !items.some(i => i.id === h.id)).concat(rest)
  let out = text
  for (const r of rest) {
    const server = r.id.slice(4)
    const lines = out.split('\n')
    const at = lines.findIndex(l => l.startsWith(`mcp__${server}__`))
    const left = lines.filter(l => !l.startsWith(`mcp__${server}__`))
    left.splice(at, 0, `mcp__${server}__* (${by.get(server)!.length} tools, names left out to save context; search them with ToolSearch "+${server} <what you need>")`)
    out = left.join('\n')
  }
  return out
}

function instructions(text: string): string {
  return text.split(/(?=^## )/m).map(part => {
    const name = /^## (.+)/.exec(part)?.[1]?.trim() ?? ''
    const h = pool.hidden.find(i => i.id === `mcp:${name.replace(/[^\w-]/g, '_')}`)
    if (h === undefined || part.length < 700) return part
    h.show += `\n${part.trim()}`
    return part.slice(0, 300).replace(/[^.\n]*$/, '').trimEnd() + '\n(Shortened; the rest comes when this server is needed.)\n'
  }).join('')
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    pool.off = await isOff($)
    await load($)
    const r = await next(e)
    if (!pool.off) await $.tool.list().catch(() => undefined) // settles which tools are deferred before the first request
    return r
  })

  on('session.compact', async ($, e, next) => {
    const r = await next(e)
    if (e.agentId === undefined) for (const k of [...answers.keys()]) if (k.includes('\n')) answers.delete(k)
    return r
  })

  on('tool.describe', async ($, e, next) => {
    const r = await next(e)
    return !pool.off && DEFER.includes(e.tool) ? { ...r, isDeferred: true } : r
  })

  on('prompt.submit', async ($, e, next) => {
    if (pool.request) pool.recent = [...pool.recent, pool.request].slice(-2)
    pool.request = e.text
    pool.off = await isOff($)
    if (pool.off) return next(e)
    const ask = [...pool.hidden, ...heavy.filter(h => !answers.has(h.id))]
    const s = await judge($, ask, 'prompt')
    // no verdict: everything hidden comes back (a deferred tool gets its line)
    const need = ask.filter(i => named(i) || s === undefined || (s[i.id] ?? 0) >= i.at)
    if (need.length === 0) return next(e)
    const ids = need.map(i => i.id)
    pool.hidden = pool.hidden.filter(h => !ids.includes(h.id))
    if (ids.includes('tool:Artifact')) answers.set('tool:Artifact', '')
    await save($)
    return next({ ...e, context: [...(e.context ?? []), 'Also available, and likely useful for this request:\n' + need.map(i => i.show).join('\n')] })
  })

  on('turn.complete', async ($, e, next) => {
    const r = await next(e)
    if (e.agentId === undefined && typeof e.answer === 'string') pool.reply = e.answer.slice(-1500)
    return r
  })

  on('prompt.attachment', async ($, e, next) => {
    if (!['skill_listing', 'deferred_tools_delta', 'mcp_instructions_delta'].includes(e.type)) return next(e)
    const key = `${e.agentId === undefined ? '' : 'agent '}${e.type}\n${e.text}`
    let text = answers.get(key)
    if (text === undefined) {
      text = e.type === 'skill_listing' ? await listing($, e.text, e.agentId !== undefined) : e.type === 'deferred_tools_delta' ? await deferred($, e.text, e.agentId !== undefined) : instructions(e.text)
      answers.set(key, text)
      if (text !== e.text) await save($)
    }
    return next({ ...e, text })
  })
}
