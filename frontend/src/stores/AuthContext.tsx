import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { apiRequest, getStoredToken, setStoredToken } from '@/services/api'
import type { User } from '@/types'

interface AuthContextValue {
  user: User | null
  loading: boolean
  theme: 'dark' | 'light' | 'high-contrast'
  setTheme: (theme: 'dark' | 'light' | 'high-contrast') => void
  reducedMotion: boolean
  setReducedMotion: (val: boolean) => void
  largeText: boolean
  setLargeText: (val: boolean) => void
  login: (identifier: string, password: string) => Promise<void>
  signup: (payload: {
    email: string
    username: string
    full_name: string
    password: string
    preferred_language: string
  }) => Promise<void>
  logout: () => void
  refreshUser: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(null)
  const [loading, setLoading] = useState(true)
  const [theme, setThemeState] = useState<'dark' | 'light' | 'high-contrast'>(() => {
    try {
      const saved =
        typeof localStorage?.getItem === 'function' ? localStorage.getItem('speakify_theme') : null
      if (saved === 'light' || saved === 'high-contrast' || saved === 'dark') return saved
    } catch {
      // ignore
    }
    return 'dark'
  })

  const applyTheme = useCallback((next: 'dark' | 'light' | 'high-contrast') => {
    const root = document.documentElement
    root.classList.remove('dark', 'light', 'high-contrast')
    if (next === 'light') {
      root.classList.add('light')
    } else if (next === 'high-contrast') {
      root.classList.add('dark', 'high-contrast')
    } else {
      root.classList.add('dark')
    }
    try {
      if (typeof localStorage?.setItem === 'function') {
        localStorage.setItem('speakify_theme', next)
      }
    } catch {
      // ignore
    }
    setThemeState(next)
  }, [])

  useEffect(() => {
    applyTheme(theme)
  }, [applyTheme, theme])

  const refreshUser = useCallback(async () => {
    const token = getStoredToken()
    if (!token) {
      setUser(null)
      setLoading(false)
      return
    }
    try {
      const data = await apiRequest<{ user: User }>('/api/auth/me')
      setUser(data.user)
      if (data.user.preferred_theme) {
        applyTheme(data.user.preferred_theme)
      }
    } catch {
      setStoredToken(null)
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [applyTheme])

  useEffect(() => {
    void refreshUser()
  }, [refreshUser])

  const login = async (identifier: string, password: string) => {
    const data = await apiRequest<{ access_token: string; user: User }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ identifier, password }),
    })
    setStoredToken(data.access_token)
    setUser(data.user)
    if (data.user.preferred_theme) {
      applyTheme(data.user.preferred_theme)
    }
  }

  const signup = async (payload: {
    email: string
    username: string
    full_name: string
    password: string
    preferred_language: string
  }) => {
    const data = await apiRequest<{ access_token: string; user: User }>('/api/auth/signup', {
      method: 'POST',
      body: JSON.stringify(payload),
    })
    setStoredToken(data.access_token)
    setUser(data.user)
  }

  const logout = () => {
    setStoredToken(null)
    setUser(null)
  }

  const [reducedMotion, setReducedMotionState] = useState<boolean>(() => {
    try {
      return typeof localStorage?.getItem === 'function' && localStorage.getItem('speakify_reduced_motion') === '1'
    } catch {
      return false
    }
  })
  const [largeText, setLargeTextState] = useState<boolean>(() => {
    try {
      return typeof localStorage?.getItem === 'function' && localStorage.getItem('speakify_large_text') === '1'
    } catch {
      return false
    }
  })

  const setReducedMotion = useCallback((val: boolean) => {
    document.documentElement.classList.toggle('reduced-motion', val)
    try {
      localStorage?.setItem('speakify_reduced_motion', val ? '1' : '0')
    } catch {
      // ignore
    }
    setReducedMotionState(val)
  }, [])

  const setLargeText = useCallback((val: boolean) => {
    document.documentElement.classList.toggle('large-text', val)
    try {
      localStorage?.setItem('speakify_large_text', val ? '1' : '0')
    } catch {
      // ignore
    }
    setLargeTextState(val)
  }, [])

  useEffect(() => {
    document.documentElement.classList.toggle('reduced-motion', reducedMotion)
    document.documentElement.classList.toggle('large-text', largeText)
  }, [reducedMotion, largeText])

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        theme,
        setTheme: applyTheme,
        reducedMotion,
        setReducedMotion,
        largeText,
        setLargeText,
        login,
        signup,
        logout,
        refreshUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
