import type { AuthenticatedUser, LoginResult, ManagedLab } from '../types/auth'

export class AuthError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
  }
}

async function request<T>(path: string, body?: object): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(50_000),
    })
  } catch {
    throw new AuthError('暂时无法连接登录服务，请稍后重试。', 0)
  }
  let data
  try {
    data = await response.json()
  } catch {
    throw new AuthError('登录服务返回无效响应，请稍后重试。', 502)
  }
  if (!response.ok) {
    throw new AuthError(
      data.message || '登录请求失败，请重新尝试。',
      response.status,
    )
  }
  return data
}

export function loginStudent(
  account: string,
  password: string,
): Promise<LoginResult> {
  return request('/auth/student/login', { account, password })
}

export function verifyStudent(code: string): Promise<LoginResult> {
  return request('/auth/student/verify', { code })
}

export async function currentUser(): Promise<AuthenticatedUser | null> {
  try {
    return (await request<{ user: AuthenticatedUser }>('/auth/me')).user
  } catch (error) {
    if (error instanceof AuthError && error.status === 401) return null
    throw error
  }
}

export async function logout(): Promise<void> {
  await request('/auth/logout', {})
}

export function loginLocal(
  account: string,
  password: string,
): Promise<LoginResult> {
  return request('/auth/local/login', { account, password })
}

export async function managedLabs(): Promise<ManagedLab[]> {
  return (await request<{ laboratories: ManagedLab[] }>('/admin/labs'))
    .laboratories
}

export async function managedLab(id: string): Promise<ManagedLab> {
  return (
    await request<{ laboratory: ManagedLab }>(
      `/admin/labs/${encodeURIComponent(id)}`,
    )
  ).laboratory
}
