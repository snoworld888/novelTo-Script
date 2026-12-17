import type { ConvertResponse, RevisionResponse, OutlineResponse, Script, ChaptersResponse } from './types'

const BASE = '/api'

function authHeaders(): Record<string, string> {
  const token = localStorage.getItem('token')
  return token ? { Authorization: `Bearer ${token}` } : {}
}

function headers(): Record<string, string> {
  return { 'Content-Type': 'application/json', ...authHeaders() }
}

// ====== Auth ======

export async function apiLogin(username: string, password: string) {
  const resp = await fetch(`${BASE}/auth/login`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  const data = await resp.json()
  if (!resp.ok) return { ok: false, message: data.detail || '登录失败' }
  return data
}

export async function apiGetProfile() {
  const resp = await fetch(`${BASE}/auth/me`, { headers: headers() })
  return resp.json()
}

export async function apiUpdateProfile(displayName: string) {
  const resp = await fetch(`${BASE}/auth/profile`, {
    method: 'POST', headers: headers(),
    body: JSON.stringify({ display_name: displayName }),
  })
  return resp.json()
}

export async function apiChangePassword(oldPassword: string, newPassword: string) {
  const resp = await fetch(`${BASE}/auth/password`, {
    method: 'POST', headers: headers(),
    body: JSON.stringify({ old_password: oldPassword, new_password: newPassword }),
  })
  if (!resp.ok) {
    const data = await resp.json()
    throw new Error(data.detail || '修改失败')
  }
  return resp.json()
}

export async function apiRegister(username: string, password: string) {
  const resp = await fetch(`${BASE}/auth/register`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  })
  const data = await resp.json()
  if (!resp.ok) return { ok: false, message: data.detail || '注册失败' }
  return data
}

// ====== Projects ======

export async function apiListProjects() {
  const resp = await fetch(`${BASE}/projects`, { headers: headers() })
  if (!resp.ok) throw new Error('Unauthorized')
  return resp.json()
}

export async function apiCreateProject(name: string, text: string = '') {
  const resp = await fetch(`${BASE}/projects`, {
    method: 'POST', headers: headers(),
    body: JSON.stringify({ name, text }),
  })
  return resp.json()
}

export async function apiGetProject(projectId: number) {
  const resp = await fetch(`${BASE}/projects/${projectId}`, { headers: headers() })
  return resp.json()
}

export async function apiSaveProject(projectId: number, text: string, scriptJson: string) {
  const resp = await fetch(`${BASE}/projects/${projectId}`, {
    method: 'PUT', headers: headers(),
    body: JSON.stringify({ text, script_json: scriptJson }),
  })
  return resp.json()
}

export async function apiDeleteProject(projectId: number) {
  const resp = await fetch(`${BASE}/projects/${projectId}`, {
    method: 'DELETE', headers: headers(),
  })
  return resp.json()
}

// ====== Revisions ======

export async function apiAddRevision(
  projectId: number, action: string, scriptJson: string, chapterCount: number, sceneCount: number,
  chapterNames: string = '', revisionId: number = 0,
) {
  const resp = await fetch(`${BASE}/projects/${projectId}/revisions`, {
    method: 'POST', headers: headers(),
    body: JSON.stringify({ action, script_json: scriptJson, chapter_count: chapterCount, scene_count: sceneCount, chapter_names: chapterNames, revision_id: revisionId }),
  })
  return resp.json()
}

export async function apiListRevisions(projectId: number) {
  const resp = await fetch(`${BASE}/projects/${projectId}/revisions`, { headers: headers() })
  return resp.json()
}

export async function apiGetRevision(projectId: number, revisionId: number) {
  const resp = await fetch(`${BASE}/projects/${projectId}/revisions/${revisionId}`, { headers: headers() })
  return resp.json()
}

// ====== Convert ======

export async function submitConvert(
  text: string, outline?: OutlineResponse, chapterIndices?: number[]
): Promise<ConvertResponse> {
  const resp = await fetch(`${BASE}/convert`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify({ text, outline: outline || null, chapter_indices: chapterIndices || null }),
  })
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(err.detail ?? '请求失败')
  }
  return resp.json()
}

export async function getStatus(taskId: string): Promise<ConvertResponse> {
  const resp = await fetch(`${BASE}/convert/${taskId}`)
  if (!resp.ok) {
    throw new Error('获取状态失败')
  }
  return resp.json()
}

export async function apiComplete(script: Script, text: string, fields?: string[]):
  Promise<{ ok: boolean; script: Script; filled: string[]; message: string }> {
  const resp = await fetch(`${BASE}/complete`, {
    method: 'POST', headers: headers(),
    body: JSON.stringify({ script, text, fields: fields ?? [] }),
  })
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(err.detail ?? '补全失败')
  }
  return resp.json()
}

export async function detectChapters(text: string): Promise<ChaptersResponse> {
  const resp = await fetch(`${BASE}/chapters`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify({ text }),
  })
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(err.detail ?? '章节检测失败')
  }
  return resp.json()
}

export async function analyzeOutline(text: string): Promise<OutlineResponse> {
  const resp = await fetch(`${BASE}/outline`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify({ text }),
  })
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(err.detail ?? '大纲分析失败')
  }
  return resp.json()
}

export async function checkConfig(): Promise<{ api_key_set: boolean }> {
  const resp = await fetch(`${BASE}/config`)
  return resp.json()
}

export async function setApiKey(apiKey: string): Promise<{ ok: boolean; message: string }> {
  const resp = await fetch(`${BASE}/config/key`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify({ api_key: apiKey }),
  })
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(err.detail ?? '设置失败')
  }
  return resp.json()
}

export async function submitRevision(
  script: Script,
  instruction: string,
): Promise<RevisionResponse> {
  const resp = await fetch(`${BASE}/revision`, {
    method: 'POST',
    headers: headers(),
    body: JSON.stringify({ script, instruction }),
  })
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(err.detail ?? 'AI 修改失败')
  }
  return resp.json()
}

// ====== 出图任务队列 ======

export interface ProduceJob {
  id: string
  project: string
  kind: string
  target: string
  status: string
  result_url?: string | null
  error?: string | null
  pos?: number
  attempt?: number
  episode_num?: number | null
}

export interface EngineEvent {
  ts: string
  action: string
  mode: string
  from?: string | null
  to?: string | null
  ok: boolean
  note?: string
}

export interface ProduceStatus {
  jobs: ProduceJob[]
  pending: number
  concurrency?: number
  max_retry?: number
  episodes?: Record<string, number>
  engine?: string
  auto_route?: boolean
  engine_snapshot?: { resident?: string; llm_ready?: boolean; h3_ready?: boolean; adapter_up?: boolean; auto_route?: boolean }
  engine_events?: EngineEvent[]
}

export async function produceBatch(
  project: string, chars: string[], withIdentity: boolean,
): Promise<{ ok: boolean; job_ids: string[]; count: number }> {
  const resp = await fetch(`${BASE}/produce/batch`, {
    method: 'POST', headers: headers(),
    body: JSON.stringify({ project, chars, with_identity: withIdentity }),
  })
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(err.detail ?? '入队失败')
  }
  return resp.json()
}

export async function produceEnqueue(
  project: string, kind: string, target: string,
): Promise<{ ok: boolean; job_id: string }> {
  const resp = await fetch(`${BASE}/produce/enqueue`, {
    method: 'POST', headers: headers(),
    body: JSON.stringify({ project, kind, target }),
  })
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(err.detail ?? '入队失败')
  }
  return resp.json()
}

export async function producePrepare(
  project: string, novelText: string, targetEpisodes: number,
): Promise<{ ok: boolean; job_id: string }> {
  const resp = await fetch(`${BASE}/produce/prepare`, {
    method: 'POST', headers: headers(),
    body: JSON.stringify({ project, novel_text: novelText, target_episodes: targetEpisodes }),
  })
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(err.detail ?? '建集入队失败')
  }
  return resp.json()
}

export async function produceSketches(
  project: string, count: number, episodeNum?: number,
): Promise<{ ok: boolean; job_ids: string[]; count: number }> {
  const resp = await fetch(`${BASE}/produce/sketches`, {
    method: 'POST', headers: headers(),
    body: JSON.stringify({ project, count, episode_num: episodeNum }),
  })
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ detail: resp.statusText }))
    throw new Error(err.detail ?? '草图入队失败')
  }
  return resp.json()
}

export async function produceStatus(): Promise<ProduceStatus> {
  const resp = await fetch(`${BASE}/produce/status`, { headers: headers() })
  return resp.json()
}
