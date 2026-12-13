import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import {
  GoogleAuthProvider,
  createUserWithEmailAndPassword,
  getRedirectResult,
  onAuthStateChanged,
  sendPasswordResetEmail,
  signInWithEmailAndPassword,
  signInWithPopup,
  signInWithRedirect,
  signOut as firebaseSignOut,
  type User,
} from 'firebase/auth'
import { auth, firebaseConfigured } from '../lib/firebase'
import { AuthContext } from './auth-context'

function configuredAuth() {
  if (!auth) throw new Error('Firebase authentication is not configured.')
  return auth
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(firebaseConfigured)

  useEffect(() => {
    if (!auth) {
      setLoading(false)
      return
    }

    const unsubscribe = onAuthStateChanged(auth, (nextUser) => {
      setUser(nextUser)
      setLoading(false)
    })
    void getRedirectResult(auth).catch(() => {
      // The auth form presents errors from interactive sign-in attempts.
    })
    return unsubscribe
  }, [])

  const signUp = useCallback(async (email: string, password: string) => {
    await createUserWithEmailAndPassword(configuredAuth(), email, password)
  }, [])

  const signIn = useCallback(async (email: string, password: string) => {
    await signInWithEmailAndPassword(configuredAuth(), email, password)
  }, [])

  const signInWithGoogle = useCallback(async () => {
    const provider = new GoogleAuthProvider()
    const isMobile = window.matchMedia('(pointer: coarse)').matches
    if (isMobile) {
      await signInWithRedirect(configuredAuth(), provider)
      return
    }
    await signInWithPopup(configuredAuth(), provider)
  }, [])

  const resetPassword = useCallback(async (email: string) => {
    await sendPasswordResetEmail(configuredAuth(), email)
  }, [])

  const signOut = useCallback(async () => {
    if (auth) await firebaseSignOut(auth)
  }, [])

  const getIdToken = useCallback(async (forceRefresh = false) => {
    const currentUser = configuredAuth().currentUser
    if (!currentUser) throw new Error('Sign in to continue.')
    return currentUser.getIdToken(forceRefresh)
  }, [])

  const value = useMemo(
    () => ({ user, loading, configured: firebaseConfigured, signUp, signIn, signInWithGoogle, resetPassword, signOut, getIdToken }),
    [user, loading, signUp, signIn, signInWithGoogle, resetPassword, signOut, getIdToken],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
