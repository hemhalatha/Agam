export class ApiRequestError extends Error {
  readonly status: number

  constructor(message: string, status: number) {
    super(message)
    this.status = status
    this.name = 'ApiRequestError'
  }
}

export type IdTokenProvider = (forceRefresh?: boolean) => Promise<string>

export async function authenticatedFetch<T>(
  baseUrl: string,
  path: string,
  getIdToken: IdTokenProvider,
  init: RequestInit = {},
  fallbackMessage = 'Request failed. Please try again.',
  onAuthExpired?: () => void | Promise<void>,
): Promise<T> {
  let token: string
  try {
    token = await getIdToken()
  } catch {
    await onAuthExpired?.()
    throw new ApiRequestError('Your sign-in session has expired. Please sign in again.', 401)
  }

  let response = await send(baseUrl, path, token, init)
  if (response.status === 401) {
    try {
      token = await getIdToken(true)
    } catch {
      await onAuthExpired?.()
      throw new ApiRequestError('Your sign-in session has expired. Please sign in again.', 401)
    }
    response = await send(baseUrl, path, token, init)
  }

  if (!response.ok) {
    let message = fallbackMessage
    try {
      const payload = await response.json() as { detail?: unknown }
      if (typeof payload.detail === 'string') message = payload.detail
      else if (Array.isArray(payload.detail)) {
        message = payload.detail
          .map((item) => typeof item?.msg === 'string' ? item.msg : '')
          .filter(Boolean)
          .join(' ') || fallbackMessage
      }
    } catch {
      // Keep the API-specific fallback when the server has no JSON body.
    }
    if (response.status === 401) {
      await onAuthExpired?.()
      message = 'Your sign-in session has expired. Please sign in again.'
    }
    throw new ApiRequestError(message, response.status)
  }

  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

async function send(
  baseUrl: string,
  path: string,
  token: string,
  init: RequestInit,
): Promise<Response> {
  return fetch(`${baseUrl}${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
      ...init.headers,
    },
  })
}
