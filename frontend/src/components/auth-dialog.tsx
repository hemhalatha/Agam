import { useEffect, useRef, useState, type FormEvent } from 'react'
import { X } from 'lucide-react'
import { useAuth } from '../context/use-auth'

type AuthDialogProps = {
  onClose: () => void
  onAuthenticated: () => void
}

function getFriendlyError(error: unknown) {
  const code = typeof error === 'object' && error !== null && 'code' in error
    ? String(error.code)
    : ''

  if (code.includes('email-already-in-use')) return 'An account already uses this email. Try signing in instead.'
  if (code.includes('invalid-credential') || code.includes('wrong-password') || code.includes('user-not-found')) {
    return 'That email and password combination could not be signed in.'
  }
  if (code.includes('weak-password')) return 'Choose a password with at least 6 characters.'
  if (code.includes('invalid-email')) return 'Enter a valid email address.'
  if (code.includes('popup-closed-by-user')) return 'Google sign-in was closed before it finished.'
  if (code.includes('popup-blocked')) return 'Your browser blocked the sign-in window. Allow pop-ups and try again.'
  if (code.includes('network-request-failed')) return 'Check your internet connection and try again.'
  return 'We couldn’t complete that request. Please try again.'
}

export default function AuthDialog({ onClose, onAuthenticated }: AuthDialogProps) {
  const { configured, signUp, signIn, signInWithGoogle, resetPassword } = useAuth()
  const [mode, setMode] = useState<'sign-in' | 'sign-up'>('sign-in')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [isSubmitting, setIsSubmitting] = useState(false)
  const emailInputRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    const oldOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    emailInputRef.current?.focus()
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', closeOnEscape)
    return () => {
      document.body.style.overflow = oldOverflow
      window.removeEventListener('keydown', closeOnEscape)
    }
  }, [onClose])

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setError('')
    setNotice('')
    setIsSubmitting(true)
    try {
      if (mode === 'sign-up') await signUp(email.trim(), password)
      else await signIn(email.trim(), password)
      onAuthenticated()
    } catch (submitError) {
      setError(getFriendlyError(submitError))
    } finally {
      setIsSubmitting(false)
    }
  }

  const continueWithGoogle = async () => {
    setError('')
    setNotice('')
    setIsSubmitting(true)
    try {
      await signInWithGoogle()
      onAuthenticated()
    } catch (googleError) {
      setError(getFriendlyError(googleError))
    } finally {
      setIsSubmitting(false)
    }
  }

  const sendResetLink = async () => {
    setError('')
    setNotice('')
    if (!email.trim()) {
      setError('Enter your email address first, and we’ll send a reset link.')
      return
    }

    setIsSubmitting(true)
    try {
      await resetPassword(email.trim())
      setNotice('If an account exists for that email, a password reset link is on its way.')
    } catch (resetError) {
      setError(getFriendlyError(resetError))
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <div className="auth-backdrop" role="presentation">
      <section className="auth-dialog" role="dialog" aria-modal="true" aria-labelledby="auth-title">
        <button type="button" className="auth-close" onClick={onClose} aria-label="Close sign in">
          <X size={20} aria-hidden="true" />
        </button>
        <p className="auth-eyebrow">WELCOME TO AGAM</p>
        <h2 id="auth-title">{mode === 'sign-up' ? 'Create your account' : 'Find your next place.'}</h2>
        <p className="auth-description">Sign in to continue your home search and keep your conversations private.</p>

        {!configured ? (
          <div className="auth-config-message" role="status">
            <strong>Authentication needs setup.</strong>
            <span>Add the Firebase web configuration values listed in the project README, then restart the frontend.</span>
          </div>
        ) : (
          <>
            <button type="button" className="auth-google" onClick={continueWithGoogle} disabled={isSubmitting}>
              <GoogleMark />
              Continue with Google
            </button>

            <div className="auth-divider"><span>or continue with email</span></div>

            <form className="auth-form" onSubmit={submit}>
              <label htmlFor="auth-email">Email</label>
              <input
                ref={emailInputRef}
                id="auth-email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="you@example.com"
              />
              <label htmlFor="auth-password">Password</label>
              <input
                id="auth-password"
                type="password"
                autoComplete={mode === 'sign-up' ? 'new-password' : 'current-password'}
                minLength={6}
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder={mode === 'sign-up' ? 'At least 6 characters' : 'Your password'}
              />
              {mode === 'sign-in' && (
                <button type="button" className="auth-text-button auth-reset" onClick={sendResetLink} disabled={isSubmitting}>
                  Forgot password?
                </button>
              )}
              {error && <p className="auth-error" role="alert">{error}</p>}
              {notice && <p className="auth-notice" role="status">{notice}</p>}
              <button className="auth-submit" type="submit" disabled={isSubmitting}>
                {isSubmitting ? 'Please wait…' : mode === 'sign-up' ? 'Create account' : 'Sign in'}
              </button>
            </form>

            <p className="auth-switch">
              {mode === 'sign-up' ? 'Already have an account?' : 'New to Agam?'}{' '}
              <button
                type="button"
                className="auth-text-button"
                onClick={() => {
                  setMode(mode === 'sign-up' ? 'sign-in' : 'sign-up')
                  setError('')
                  setNotice('')
                }}
              >
                {mode === 'sign-up' ? 'Sign in' : 'Create an account'}
              </button>
            </p>
          </>
        )}
      </section>
    </div>
  )
}

function GoogleMark() {
  return (
    <svg viewBox="0 0 48 48" aria-hidden="true" className="google-mark">
      <path fill="#4285F4" d="M43.6 24.5c0-1.4-.1-2.8-.4-4.1H24v7.8h11a9.4 9.4 0 0 1-4.1 6.2v5.1h6.6c3.9-3.6 6.1-8.8 6.1-15Z" />
      <path fill="#34A853" d="M24 44c5.5 0 10.1-1.8 13.5-4.9l-6.6-5.1c-1.8 1.2-4.1 2-6.9 2-5.3 0-9.8-3.6-11.4-8.4H5.8v5.3A20.4 20.4 0 0 0 24 44Z" />
      <path fill="#FBBC05" d="M12.6 27.6a12.2 12.2 0 0 1 0-7.2v-5.3H5.8a20.4 20.4 0 0 0 0 17.8l6.8-5.3Z" />
      <path fill="#EA4335" d="M24 12c3 0 5.7 1 7.8 3.1l5.9-5.9C34.1 5.8 29.5 4 24 4A20.4 20.4 0 0 0 5.8 15.1l6.8 5.3C14.2 15.6 18.7 12 24 12Z" />
    </svg>
  )
}
