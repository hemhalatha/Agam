import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ApiRequestError, authenticatedFetch } from '../src/lib/authenticated-fetch.ts'

test('refreshes a Firebase token once after a 401 and retries the request', async () => {
  const originalFetch = globalThis.fetch
  const requests: Request[] = []
  const tokens: boolean[] = []
  globalThis.fetch = async (input, init) => {
    requests.push(new Request(input, init))
    return requests.length === 1
      ? new Response(JSON.stringify({ detail: 'Expired token' }), { status: 401 })
      : new Response(JSON.stringify({ data: ['saved home'] }), { status: 200 })
  }
  try {
    const result = await authenticatedFetch<{ data: string[] }>(
      'https://api.example',
      '/wishlist',
      async (forceRefresh = false) => {
        tokens.push(forceRefresh)
        return forceRefresh ? 'fresh-token' : 'expired-token'
      },
    )

    assert.deepEqual(result, { data: ['saved home'] })
    assert.deepEqual(tokens, [false, true])
    assert.equal(requests[0].headers.get('authorization'), 'Bearer expired-token')
    assert.equal(requests[1].headers.get('authorization'), 'Bearer fresh-token')
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('stops after one failed refresh and expires the local session', async () => {
  const originalFetch = globalThis.fetch
  const requests: Request[] = []
  const tokens: boolean[] = []
  let expiredSessionCalls = 0
  globalThis.fetch = async (input, init) => {
    requests.push(new Request(input, init))
    return new Response(JSON.stringify({ detail: 'Invalid token' }), { status: 401 })
  }
  try {
    await assert.rejects(
      authenticatedFetch(
        'https://api.example',
        '/conversations',
        async (forceRefresh = false) => {
          tokens.push(forceRefresh)
          if (forceRefresh) throw new Error('Refresh rejected')
          return 'expired-token'
        },
        {},
        'Could not load conversations.',
        () => { expiredSessionCalls += 1 },
      ),
      (error: unknown) => error instanceof ApiRequestError && error.status === 401,
    )

    assert.equal(requests.length, 1)
    assert.deepEqual(tokens, [false, true])
    assert.equal(expiredSessionCalls, 1)
  } finally {
    globalThis.fetch = originalFetch
  }
})

test('does not retry the same invalid token repeatedly', async () => {
  const originalFetch = globalThis.fetch
  let requestCount = 0
  let expiredSessionCalls = 0
  globalThis.fetch = async () => {
    requestCount += 1
    return new Response(JSON.stringify({ detail: 'Invalid token' }), { status: 401 })
  }
  try {
    await assert.rejects(
      authenticatedFetch(
        'https://api.example',
        '/wishlist',
        async (forceRefresh = false) => forceRefresh ? 'fresh-but-rejected' : 'old-token',
        {},
        'Wishlist request failed.',
        () => { expiredSessionCalls += 1 },
      ),
      (error: unknown) => error instanceof ApiRequestError && error.status === 401,
    )
    assert.equal(requestCount, 2)
    assert.equal(expiredSessionCalls, 1)
  } finally {
    globalThis.fetch = originalFetch
  }
})
