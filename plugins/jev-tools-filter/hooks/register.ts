import type { Register } from 'claude-code'

// Hidden means: out of the context, still callable. A skill keeps its name, a tool server keeps one line and is
// found by ToolSearch. Nothing already sent is ever changed: what a later prompt needs is added after it.
const DEFER = ['Artifact', 'Workflow', 'ScheduleWakeup', 'ReportFindings', 'SendFeedback', 'ListAgents']
const SKILL_AT = 0.2 // below this Jev leans to "not used": the name only
const FULL_AT = 0.5 // from here Jev leans to "used": the whole description; in between, its first sentence and when to use it
const SERVER_AT = 0.2
const SERVER_TOOLS = 20 // a smaller server's names cost less than a wrong guess
// A server kept off until a request needs it: no process, no tool names, no instructions (the user, 2026-12-10: rea
// stays installed, Jev decides). Jev reads `text` with each prompt and each subagent's task, at SERVER_AT; calling one
// of `skills` or searching for the server's tools connects it too. Once connected it stays for the session.
const HOLD: Record<string, { text: string; skills: string[] }> = {
  rea: {
    text: 'Tool server "rea" (about 270 tools): reverse engineering of compiled or packaged software: native binaries (Mach-O, ELF, PE), decompiling and disassembly, managed code (.NET, Java, Android APK), Electron and JavaScript bundles, firmware, browser pages and running processes (Frida, gdb). Use when the request asks to inspect, decompile, trace or explain a shipped program, app bundle, binary or firmware; not for reading ordinary source code.',
    skills: ['reverse-engineer-anything'],
  },
}

type Item = { id: string; text: string; show: string; at: number }
type Pool = { hidden: Item[]; hinted: string[]; wanted: string[]; request: string; recent: string[]; reply: string; off: boolean }
type Verdict = { scores: Record<string, number>; briefs: Record<string, string> }

const pool: Pool = { hidden: [], hinted: [], wanted: [], request: '', recent: [], reply: '', off: false }
let loading: Promise<void> | undefined
// Jev failed this turn: it is not asked again until the next prompt, and nothing hidden comes back (the user, 2026-12-10:
// 「這次失敗，這次先照舊，下次再判斷」; until 0.2.10 one failure revealed all 63 hidden items and the session never hid again)
let turn = 0
let down = -1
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
    await $.fs.write(`${await home($)}/sessions/${await $.session.id()}.json`, JSON.stringify({ hidden: pool.hidden, hinted: pool.hinted, wanted: pool.wanted, answers: [...answers] }))
  } catch {}
}

async function load($: any): Promise<void> {
  try {
    const was = JSON.parse(await $.fs.read(`${await home($)}/sessions/${await $.session.id()}.json`))
    pool.hidden = was.hidden
    pool.hinted = was.hinted ?? []
    pool.wanted = was.wanted ?? []
    for (const [k, v] of was.answers) answers.set(k, v)
  } catch {}
}

// once a process: the engine may ask about a held server before session.start has read the saved session
function loaded($: any): Promise<void> {
  return (loading ??= load($))
}

function held(): Item[] {
  return Object.entries(HOLD).filter(([s]) => !pool.wanted.includes(s)).map(([s, h]) => ({ id: `mcp:${s}`, at: SERVER_AT, text: h.text,
    show: `The tool server "${s}" is connected now: find its tools with ToolSearch, "+${s} <what you need>".` }))
}

const isHeld = (i: Item): boolean => i.id.startsWith('mcp:') && i.id.slice(4) in HOLD

// Connects a held server for the rest of the session; remembered, so a resumed session gets it at its start.
async function bring($: any, server: string): Promise<void> {
  if (pool.wanted.includes(server)) return
  pool.wanted = [...pool.wanted, server]
  await save($)
  await $.mcp.connect(server).catch(() => undefined)
}

// macOS and Linux: the system Python (/usr/bin/python3), so a pyenv or conda Python on PATH is never picked up.
// Windows has no /usr/bin: the `python` on PATH.
let py: string | undefined
async function python($: any): Promise<string> {
  py ??= (await $.env.get('OS')) === 'Windows_NT' ? 'python' : '/usr/bin/python3'
  return py
}

async function judge($: any, items: Item[], where: string, request = pool.request): Promise<Verdict | undefined> {
  if (pool.off || !request || items.length === 0 || down === turn) return undefined
  try {
    const ran = await $.process.run([await python($), `${$.plugin.root}/scripts/judge.py`, where, await $.session.id()], {
      timeoutMs: 4000, // up to three Jev requests (the Choice, the yes/no, the comparison); 4 s a wait, 8 s at most before the first reply (the user, 2026-12-10: was 12, 24 s when Jev hung; real calls: median 1 s, slowest seen 2.8 s)
      stdin: JSON.stringify({ request, recent: pool.recent, reply: pool.reply, cwd: await $.session.cwd(), items: items.map(i => ({ id: i.id, text: i.text, at: i.at })) }),
    })
    const got = JSON.parse(ran.stdout)
    if (got.scores) return { scores: got.scores, briefs: got.briefs ?? {} }
  } catch {}
  down = turn
  return undefined
}

// No verdict for a list seen for the first time (Jev failed on the first prompt): the rule with no Jev. Skills by name only
// and large servers one line, as a wrongly hidden skill costs little (Claude found 7 of 8 by name) and the next prompt
// adds what it needs; a capability the request names, and a held server something already connected, are shown.
function untouched(items: Item[]): Verdict | undefined {
  return pool.off ? undefined : { scores: Object.fromEntries(items.map(i => [i.id, isHeld(i) && pool.wanted.includes(i.id.slice(4)) ? 1 : 0])), briefs: {} }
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
function named(i: Item, request = pool.request): boolean {
  const full = i.id.slice(i.id.indexOf(':') + 1)
  const short = full.split(':').pop()!
  return [full, short].some(n => n.length >= 4 && new RegExp(`(^|[^A-Za-z0-9_-])${n.replace(/[^\w-]/g, '\\$&')}(?![A-Za-z0-9_-])`, 'i').test(request))
}

function needed(i: Item, s: Record<string, number>): boolean {
  return (s[i.id] ?? 1) >= i.at || named(i)
}

// a skill shown in full only when Jev leans to "used" (or it is named); a tool keeps its one threshold, its line is short
function full(i: Item, s: Record<string, number>): boolean {
  return named(i) || (s[i.id] ?? 1) >= (i.id.startsWith('skill:') ? Math.max(i.at, FULL_AT) : i.at)
}

function hint(i: Item, v: Verdict): string | undefined {
  return i.id.startsWith('skill:') && !full(i, v.scores) && needed(i, v.scores) && v.briefs[i.id] ? `- ${i.id.slice(6)}: ${v.briefs[i.id]!.replace(/^[\w:.-]+: /, '')}` : undefined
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
  const v: Verdict | undefined = agent ? { scores: settled(items), briefs: {} } : (await judge($, items, 'skills')) ?? untouched(items)
  if (v === undefined || (agent && items.every(i => v.scores[i.id] === 1))) return text
  const keep = items.filter(i => full(i, v.scores))
  const hints = items.filter(i => !keep.includes(i) && hint(i, v) !== undefined)
  const rest = items.filter(i => !keep.includes(i))
  pool.hidden = pool.hidden.filter(h => !items.some(i => i.id === h.id)).concat(rest)
  pool.hinted = [...new Set([...pool.hinted, ...hints.map(i => i.id)])]
  const head = text.slice(0, Math.max(0, text.indexOf(all[0]!.show)))
  return head + [...keep.map(i => i.show), ...hints.map(i => hint(i, v)!)].join('\n') + '\n\nMore skills, by name only to save context. Each is available: when the name fits the work, call Skill with it and its instructions load.\n' + [...rest, ...quiet].map(i => i.id.slice(6)).join(', ')
}

// Jev's server scores for the request at hand. The tool list and the instructions block arrive in either order, so both
// read one verdict (2026-12-10: rea's instructions stayed whole while its tool names were one line).
const serverScores = new Map<string, number>()
async function scoreServers($: any, items: Item[]): Promise<Verdict | undefined> {
  const key = (i: Item) => `${pool.request}\n${i.id}`
  const ask = items.filter(i => !serverScores.has(key(i)))
  if (ask.length > 0) {
    const v = await judge($, ask, 'servers')
    if (v === undefined) return undefined
    for (const i of ask) serverScores.set(key(i), v.scores[i.id] ?? 1)
  }
  return { scores: Object.fromEntries(items.map(i => [i.id, serverScores.get(key(i))!])), briefs: {} }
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
  const v: Verdict | undefined = agent ? { scores: settled(items), briefs: {} } : (await scoreServers($, items)) ?? untouched(items)
  if (v === undefined) return text
  const rest = items.filter(i => !needed(i, v.scores))
  // one hidden already (its instructions came first) keeps its entry, and with it the instructions it holds back
  pool.hidden = pool.hidden.filter(h => !items.some(i => i.id === h.id) || rest.some(r => r.id === h.id)).concat(rest.filter(r => !pool.hidden.some(h => h.id === r.id)))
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

async function instructions($: any, text: string, agent: boolean): Promise<string> {
  const out: string[] = []
  for (const part of text.split(/(?=^## )/m)) {
    const name = /^## (.+)/.exec(part)?.[1]?.trim() ?? ''
    const id = `mcp:${name.replace(/[^\w-]/g, '_')}`
    let h = pool.hidden.find(i => i.id === id)
    // a held server's block can come before its tool list: judged here, on the verdict the tool list will read
    if (h === undefined && !agent && name in HOLD && part.length >= 700) {
      const i: Item = { id, at: SERVER_AT, text: HOLD[name]!.text, show: `The tool server "${name}": find its tools with ToolSearch, "+${name} <what you need>".` }
      const v = await scoreServers($, [i])
      if (v !== undefined && !needed(i, v.scores)) pool.hidden = [...pool.hidden, (h = i)]
    }
    if (h === undefined || part.length < 700) {
      out.push(part)
      continue
    }
    h.show += `\n${part.trim()}`
    out.push(part.slice(0, 300).replace(/[^.\n]*$/, '').trimEnd() + '\n(Shortened; the rest comes when this server is needed.)\n')
  }
  return out.join('')
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    pool.off = await isOff($)
    await loaded($)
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
    turn++
    pool.off = await isOff($)
    if (pool.off) return next(e)
    const ask = [...pool.hidden, ...heavy.filter(h => !answers.has(h.id)), ...held()]
    const v = await judge($, ask, 'prompt')
    // no verdict: nothing changes this turn; only what the prompt names (or a typed slash command) comes back
    const s = v?.scores ?? {}
    // a held server's skill typed as a slash command needs no verdict
    const typed = (i: Item) => isHeld(i) && HOLD[i.id.slice(4)]!.skills.some(n => e.command?.name === n || !!e.command?.name.endsWith(`:${n}`))
    const need = ask.filter(i => named(i) || typed(i) || (v !== undefined && (s[i.id] ?? 0) >= i.at && full(i, s)))
    for (const i of need) if (isHeld(i)) await bring($, i.id.slice(4)).catch(() => undefined)
    // in between: one line (what it is, when to use it), once a session; it stays hidden, so a later prompt can still bring the whole of it
    const hints = v === undefined ? [] : ask.filter(i => !need.includes(i) && !pool.hinted.includes(i.id) && hint(i, v) !== undefined)
    if (need.length === 0 && hints.length === 0) return next(e)
    const ids = need.map(i => i.id)
    pool.hidden = pool.hidden.filter(h => !ids.includes(h.id))
    pool.hinted = [...pool.hinted, ...hints.map(i => i.id)]
    if (ids.includes('tool:Artifact')) answers.set('tool:Artifact', '')
    await save($)
    const lines = [...need.map(i => i.show), ...hints.map(i => hint(i, v!)!)]
    return next({ ...e, context: [...(e.context ?? []), 'Also available, and likely useful for this request:\n' + lines.join('\n')] })
  })

  // A held server is never dialed at the start; $.mcp.connect (this mod's own call) lets it through.
  on('mcp.connect', async ($, e, next) => {
    const server = e.server.split(':').pop()!
    if (next.origin.plugin !== 'engine' || !(server in HOLD)) return next(e)
    const hold = await (async () => !(await isOff($)) && (await loaded($), !pool.wanted.includes(server)))().catch(() => false)
    if (!hold) return next(e)
    return { value: { isConnected: false as const, reason: 'disabled' as const, message: `jev-tools-filter keeps ${server} off until a request needs it` } }
  })

  // A subagent's task is judged on its own: a held server it needs is connected before it starts.
  on('agent.spawn', async ($, e, next) => {
    const ask = held()
    if (ask.length > 0) try {
      if (!(await isOff($))) {
        const v = await judge($, ask, 'servers', e.prompt)
        for (const i of ask) if (named(i) || named(i, e.prompt) || (v !== undefined && (v.scores[i.id] ?? 0) >= i.at)) await bring($, i.id.slice(4))
      }
    } catch {}
    return next(e)
  })

  // Claude reaching for a held server by its skill or by searching for its tools brings it in, whatever Jev said.
  on('tool.call', { tool: 'Skill' }, async ($, e, next) => {
    for (const [s, h] of Object.entries(HOLD)) if (h.skills.some(n => e.skill === n || e.skill.endsWith(`:${n}`))) await bring($, s).catch(() => undefined)
    return next(e)
  })

  on('tool.call', { tool: 'ToolSearch' }, async ($, e, next) => {
    for (const s of Object.keys(HOLD)) if (new RegExp(`(^|[^A-Za-z0-9])${s}(?![A-Za-z0-9])`, 'i').test(e.query)) await bring($, s).catch(() => undefined)
    return next(e)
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
      text = e.type === 'skill_listing' ? await listing($, e.text, e.agentId !== undefined) : e.type === 'deferred_tools_delta' ? await deferred($, e.text, e.agentId !== undefined) : await instructions($, e.text, e.agentId !== undefined)
      answers.set(key, text)
      if (text !== e.text) await save($)
    }
    return next({ ...e, text })
  })
}
