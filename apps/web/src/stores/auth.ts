import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { authApi, type AuthUser } from '@/api'
import { setCsrfToken } from '@/api/client'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<AuthUser | null>(null)
  const csrfToken = ref<string | null>(null)
  const initialized = ref(false)
  let initializing: Promise<void> | null = null

  const isAdmin = computed(() => user.value?.role === 'admin')
  const mustChangePassword = computed(() => user.value?.mustChangePassword === true)

  function setSession(nextUser: AuthUser | null, token: string | null): void {
    user.value = nextUser
    csrfToken.value = token
    setCsrfToken(token)
    initialized.value = true
  }

  async function initialize(): Promise<void> {
    if (initialized.value) return
    if (initializing) return initializing
    initializing = authApi.session()
      .then((session) => setSession(session.user, session.csrfToken))
      .catch(() => setSession(null, null))
      .finally(() => { initializing = null })
    return initializing
  }

  async function login(email: string, password: string): Promise<void> {
    const session = await authApi.login(email, password)
    setSession(session.user, session.csrfToken)
  }

  async function logout(): Promise<void> {
    try {
      await authApi.logout()
    } finally {
      clear()
    }
  }

  async function changePassword(currentPassword: string | undefined, newPassword: string): Promise<void> {
    await authApi.changePassword(currentPassword, newPassword)
    clear()
  }

  function clear(): void {
    setSession(null, null)
  }

  return { user, csrfToken, initialized, isAdmin, mustChangePassword, initialize, login, logout, changePassword, clear }
})
