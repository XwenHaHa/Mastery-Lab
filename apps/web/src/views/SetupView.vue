<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { authApi } from '@/api'
import { useAuthStore } from '@/stores/auth'

const router = useRouter()
const auth = useAuthStore()
const email = ref('')
const password = ref('')
const confirmPassword = ref('')
const setupToken = ref('')
const enabled = ref(false)
const busy = ref(false)
const error = ref('')

onMounted(async () => {
  try {
    const status = await authApi.setupStatus()
    enabled.value = status.setupRequired && status.setupEnabled
    if (!status.setupRequired) await router.replace({ name: 'login' })
  } catch {
    error.value = '无法获取初始化状态，请确认服务正常后刷新页面。'
  }
})

async function submit(): Promise<void> {
  if (busy.value) return
  error.value = ''
  if (password.value !== confirmPassword.value) {
    error.value = '两次输入的密码不一致。'
    return
  }

  busy.value = true
  try {
    await authApi.setup(email.value.trim(), password.value, setupToken.value)
    await auth.login(email.value.trim(), password.value)
    await router.replace({ name: 'dashboard' })
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '创建管理员失败，请检查初始化令牌后重试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="setup-page">
    <section class="setup-panel">
      <p class="eyebrow">MASTERY LAB · 首次设置</p>
      <h1>创建管理员</h1>
      <p class="intro">创建管理员账户以开始使用 Mastery Lab。完成后，首次初始化入口将自动关闭。</p>

      <div v-if="!enabled" class="setup-notice" role="status">
        <strong>初始化暂不可用</strong>
        <span>请先在服务器环境变量中配置 MASTERY_LAB_AUTH_SETUP_TOKEN，再刷新此页面。</span>
      </div>

      <form v-else class="setup-form" @submit.prevent="submit">
        <label for="setup-email">管理员邮箱</label>
        <el-input id="setup-email" v-model="email" type="email" autocomplete="email" placeholder="name@example.com" required maxlength="254" />

        <label for="setup-token">初始化令牌</label>
        <el-input id="setup-token" v-model="setupToken" type="password" autocomplete="off" show-password required minlength="32" maxlength="256" />
        <small>请输入部署时配置的初始化令牌。</small>

        <label for="setup-password">设置密码</label>
        <el-input id="setup-password" v-model="password" type="password" autocomplete="new-password" show-password required minlength="12" maxlength="256" />

        <label for="setup-confirm-password">确认密码</label>
        <el-input id="setup-confirm-password" v-model="confirmPassword" type="password" autocomplete="new-password" show-password required minlength="12" maxlength="256" />

        <p v-if="error" class="setup-error" role="alert">{{ error }}</p>
        <el-button class="submit-button" type="primary" native-type="submit" :loading="busy">创建管理员并登录</el-button>
      </form>

      <p v-if="!enabled && error" class="setup-error" role="alert">{{ error }}</p>
      <p class="security-note">密码会安全保存。初始化入口仅在尚未创建用户时开放。</p>
    </section>
  </main>
</template>

<style scoped>
.setup-page { display: grid; min-height: 100vh; place-items: center; padding: 32px 18px; background: var(--ml-bg); }
.setup-panel { width: min(100%, 480px); padding: 40px; border: 1px solid var(--ml-border); border-radius: 12px; background: var(--ml-surface); box-shadow: 0 24px 70px rgb(0 0 0 / 18%); }
.eyebrow { margin: 0 0 10px; color: var(--ml-accent); font-size: 11px; font-weight: 700; letter-spacing: .12em; }
h1 { margin: 0; color: var(--ml-text); font-size: 26px; letter-spacing: -.03em; }
.intro { margin: 10px 0 28px; color: var(--ml-text-2); font-size: 13px; }
.setup-form { display: grid; gap: 10px; }
.setup-form label { margin-top: 8px; color: var(--ml-text-2); font-size: 12px; font-weight: 650; }
.setup-form small { margin-top: -5px; color: var(--ml-text-3); font-size: 11px; }
.submit-button { width: 100%; margin-top: 14px; }
.setup-notice { display: grid; gap: 6px; padding: 14px; border: 1px solid var(--ml-border); border-radius: 8px; color: var(--ml-text-2); font-size: 12px; }
.setup-notice strong { color: var(--ml-text); }
.setup-error { margin: 8px 0 0; color: var(--el-color-danger); font-size: 12px; }
.security-note { margin: 22px 0 0; color: var(--ml-text-3); font-size: 11px; }
@media (max-width: 520px) { .setup-panel { padding: 28px 22px; } }
</style>