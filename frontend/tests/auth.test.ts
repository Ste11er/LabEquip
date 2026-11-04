import assert from 'node:assert/strict'
import { afterEach, test } from 'node:test'
import {
  AuthError,
  currentUser,
  loginStudent,
  loginLocal,
  managedLabs,
  managedLab,
  logout,
  verifyStudent,
} from '../src/api/auth.ts'

const originalFetch = globalThis.fetch
afterEach(() => {
  globalThis.fetch = originalFetch
})

test('student password and SMS requests use cookies and JSON, without persistent browser storage', async () => {
  const calls: [unknown, RequestInit | undefined][] = []
  globalThis.fetch = async (url, init) => {
    calls.push([url, init])
    return Response.json({ status: 'mfa_required', expires_in: 300 })
  }
  await loginStudent('student', 'secret')
  await verifyStudent('123456')
  await logout()
  assert.equal(calls[0][0], '/api/auth/student/login')
  assert.deepEqual(JSON.parse(String(calls[0][1]?.body)), {
    account: 'student',
    password: 'secret',
  })
  assert.equal(calls[1][0], '/api/auth/student/verify')
  assert.deepEqual(JSON.parse(String(calls[1][1]?.body)), { code: '123456' })
  assert.equal(calls[2][0], '/api/auth/logout')
  for (const [, init] of calls) {
    assert.equal(init?.credentials, 'same-origin')
    assert.equal(init?.cache, 'no-store')
  }
})

test('only an unauthenticated response becomes a null current user', async () => {
  globalThis.fetch = async () =>
    Response.json({ message: '请先登录' }, { status: 401 })
  assert.equal(await currentUser(), null)
  globalThis.fetch = async () =>
    Response.json({ message: '数据库不可用' }, { status: 503 })
  await assert.rejects(
    currentUser(),
    (error: unknown) => error instanceof AuthError && error.status === 503,
  )
})

test('network failures produce a usable error', async () => {
  globalThis.fetch = async () => {
    throw new TypeError('fetch failed')
  }
  await assert.rejects(
    loginStudent('student', 'secret'),
    (error: unknown) => error instanceof AuthError && error.status === 0,
  )
})

test('a non-JSON gateway response produces a usable error', async () => {
  globalThis.fetch = async () =>
    new Response('<html>unavailable</html>', { status: 502 })
  await assert.rejects(
    currentUser(),
    (error: unknown) => error instanceof AuthError && error.status === 502,
  )
})

test('local login sends credentials without a client-controlled role', async () => {
  globalThis.fetch = async (url, init) => {
    assert.equal(url, '/api/auth/local/login')
    assert.deepEqual(JSON.parse(String(init?.body)), {
      account: 'teacher-a',
      password: 'secret',
    })
    return Response.json({
      status: 'authenticated',
      user: { id: '1', account: 'teacher-a', name: '教师', role: 'teacher' },
    })
  }
  const result = await loginLocal('teacher-a', 'secret')
  assert.equal(result.status, 'authenticated')
})

test('session restore supports staff identity and management uses protected routes', async () => {
  globalThis.fetch = async (url) => {
    if (url === '/api/auth/me')
      return Response.json({
        user: {
          id: '1',
          account: 'admin-a',
          name: '管理员',
          role: 'administrator',
        },
      })
    if (url === '/api/admin/labs')
      return Response.json({
        laboratories: [{ id: '3', code: 'LAB-A', name: '实验室甲' }],
      })
    assert.equal(url, '/api/admin/labs/3')
    return Response.json({
      laboratory: { id: '3', code: 'LAB-A', name: '实验室甲' },
    })
  }
  assert.equal((await currentUser())?.role, 'administrator')
  assert.equal((await managedLabs())[0].id, '3')
  assert.equal((await managedLab('3')).code, 'LAB-A')
})
