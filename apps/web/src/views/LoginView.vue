<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const email = ref('')
const password = ref('')
const busy = ref(false)
const error = ref('')

async function submit(): Promise<void> {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    await auth.login(email.value.trim(), password.value)
    if (auth.mustChangePassword) {
      await router.replace({ name: 'account-password' })
      return
    }
    const next = typeof route.query.next === 'string' && route.query.next.startsWith('/') && !route.query.next.startsWith('//')
      ? route.query.next
      : '/'
    await router.replace(next)
  } catch {
    error.value = '邮箱或密码不正确，或登录暂时受限。请检查后重试。'
    ElMessage.error(error.value)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="auth-page">
    <div class="auth-grid" aria-hidden="true" />
    <section class="auth-layout">
      <div class="auth-intro">
        <span class="auth-brand-mark" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="22" height="22" fill="none">
            <path d="M4 19V6.5L12 15l8-8.5V19" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </span>
        <p class="auth-eyebrow">MASTERY LAB · 学习工作室</p>
        <h1>把复杂知识，<br>学成自己的能力。</h1>
        <p class="auth-description">一位耐心的 AI 老师，陪你从理解、演练到独立掌握。你的课程与学习记录只对你开放。</p>
        <div class="auth-note"><span /> 私有学习空间 · 邀请制账号</div>
      </div>

      <form class="auth-form" @submit.prevent="submit">
        <div>
          <p class="form-kicker">欢迎回来</p>
          <h2>登录你的空间</h2>
          <p class="form-subtitle">使用管理员提供的邮箱与密码继续学习。</p>
        </div>

        <label class="field-label" for="login-email">邮箱</label>
        <el-input
          id="login-email"
          v-model="email"
          type="email"
          autocomplete="username"
          placeholder="name@example.com"
          size="large"
          required
          maxlength="254"
        />

        <label class="field-label" for="login-password">密码</label>
        <el-input
          id="login-password"
          v-model="password"
          type="password"
          autocomplete="current-password"
          placeholder="输入你的密码"
          size="large"
          show-password
          required
          maxlength="256"
        />

        <p v-if="error" class="form-error" role="alert">{{ error }}</p>
        <el-button class="submit-button" type="primary" size="large" native-type="submit" :loading="busy">
          安全登录
        </el-button>
        <p class="privacy-note">登录凭据通过加密连接发送。密码不会以明文形式存储。</p>
      </form>
    </section>
    <footer class="auth-footer">MASTERY LAB <span>·</span> 专注理解，逐步掌握</footer>
  </main>
</template>

<style scoped>
.auth-page {
  position: relative;
  display: grid;
  min-height: 100vh;
  overflow: hidden;
  place-items: center;
  padding: 56px 28px 84px;
  background: var(--ml-bg);
}

.auth-grid {
  position: absolute;
  inset: 0;
  pointer-events: none;
  opacity: 0.34;
  background-image: linear-gradient(var(--ml-border) 1px, transparent 1px), linear-gradient(90deg, var(--ml-border) 1px, transparent 1px);
  background-position: center;
  background-size: 72px 72px;
  mask-image: linear-gradient(90deg, black, transparent 78%);
}

.auth-layout {
  position: relative;
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(360px, 460px);
  width: min(100%, 1032px);
  min-height: 570px;
  overflow: hidden;
  background: var(--ml-surface);
  border: 1px solid var(--ml-border-strong);
  border-radius: 16px;
  box-shadow: 0 28px 90px rgba(8, 12, 30, 0.2);
}

.auth-intro {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
  padding: 64px 68px;
  background: linear-gradient(145deg, var(--ml-surface-2), var(--ml-surface));
  border-right: 1px solid var(--ml-border);
}

.auth-brand-mark {
  display: grid;
  width: 42px;
  height: 42px;
  place-items: center;
  color: white;
  background: #5266c8;
  border-radius: 11px;
  box-shadow: 0 8px 20px rgba(82, 102, 200, 0.23);
}

.auth-eyebrow,
.form-kicker {
  margin: 30px 0 12px;
  color: var(--ml-accent);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.12em;
}

.auth-intro h1 {
  margin: 0;
  color: var(--ml-text);
  font-size: clamp(34px, 4vw, 48px);
  font-weight: 650;
  letter-spacing: -0.055em;
  line-height: 1.24;
}

.auth-description {
  max-width: 400px;
  margin: 22px 0 0;
  color: var(--ml-text-2);
  font-size: 15px;
  line-height: 1.85;
}

.auth-note {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  margin-top: 44px;
  color: var(--ml-text-3);
  font-size: 12px;
}

.auth-note span {
  width: 7px;
  height: 7px;
  background: #59a67b;
  border-radius: 50%;
  box-shadow: 0 0 0 4px rgba(89, 166, 123, 0.12);
}

.auth-form {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 58px 48px;
}

.form-kicker {
  margin: 0 0 10px;
}

.auth-form h2 {
  margin: 0;
  color: var(--ml-text);
  font-size: 26px;
  font-weight: 650;
  letter-spacing: -0.035em;
}

.form-subtitle {
  margin: 10px 0 30px;
  color: var(--ml-text-3);
  font-size: 13px;
  line-height: 1.7;
}

.field-label {
  margin: 18px 0 8px;
  color: var(--ml-text-2);
  font-size: 12px;
  font-weight: 600;
}

.submit-button {
  width: 100%;
  margin-top: 26px;
  font-weight: 600;
}

.form-error {
  margin: 12px 0 0;
  color: var(--el-color-danger);
  font-size: 12px;
}

.privacy-note {
  margin: 18px 0 0;
  color: var(--ml-text-3);
  font-size: 11px;
  line-height: 1.7;
  text-align: center;
}

.auth-footer {
  position: absolute;
  bottom: 28px;
  color: var(--ml-text-3);
  font-size: 10px;
  letter-spacing: 0.08em;
}

.auth-footer span {
  padding: 0 6px;
  color: var(--ml-accent);
}

@media (max-width: 760px) {
  .auth-page { padding: 20px 14px 64px; }
  .auth-layout { grid-template-columns: 1fr; min-height: auto; }
  .auth-intro { padding: 28px 28px 22px; border-right: 0; border-bottom: 1px solid var(--ml-border); }
  .auth-brand-mark { width: 36px; height: 36px; }
  .auth-eyebrow { margin-top: 20px; }
  .auth-intro h1 { font-size: 31px; }
  .auth-description { margin-top: 14px; font-size: 13px; }
  .auth-note { margin-top: 20px; }
  .auth-form { padding: 32px 28px 36px; }
}
</style>
