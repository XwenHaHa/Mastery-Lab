<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Close, Cpu, DataBoard, Hide, Menu, Moon, Notebook, Reading, Setting, Sunny, User, View, Warning } from '@element-plus/icons-vue'

import { useSystemStore } from '@/stores/system'
import { useThemeStore } from '@/stores/theme'
import { useAuthStore } from '@/stores/auth'
import { usePrivacyStore } from '@/stores/privacy'
import PrivacyShield from '@/components/PrivacyShield.vue'

const route = useRoute()
const mobileNavOpen = ref(false)
const system = useSystemStore()
const theme = useThemeStore()
const auth = useAuthStore()
const privacy = usePrivacyStore()
const router = useRouter()

const navGroups = [
  {
    label: '学习',
    items: [
      { name: 'dashboard', label: '学习首页', icon: DataBoard, to: { name: 'dashboard' } },
      { name: 'courses', label: '我的课程', icon: Reading, to: { name: 'courses' } },
      { name: 'learning', label: '学习记录与报告', icon: Notebook, to: { name: 'learning' } },
      { name: 'mistakes', label: '错题与薄弱点', icon: Warning, to: { name: 'mistakes' } },
    ],
  },
  {
    label: '偏好设置',
    items: [
      { name: 'models', label: '模型配置', icon: Cpu, to: { name: 'models' } },
      { name: 'settings', label: '设置', icon: Setting, to: { name: 'settings' } },
      { name: 'admin-users', label: '用户管理', icon: User, to: { name: 'admin-users' } },
    ],
  },
]

const pageTitle = computed(() => (typeof route.meta.title === 'string' ? route.meta.title : 'Mastery Lab'))

const activeName = computed(() => {
  const name = String(route.name ?? '')
  if (name.startsWith('course')) return 'courses'
  if (name === 'mistakes') return 'mistakes'
  if (name.startsWith('learning')) return 'learning'
  return name
})
watch(() => route.fullPath, () => {
  mobileNavOpen.value = false
})

let timer: number | undefined

onMounted(() => {
  void system.refresh()
  timer = window.setInterval(() => void system.refresh(), 30_000)
})

onBeforeUnmount(() => {
  if (timer) window.clearInterval(timer)
})

function toggleTheme(): void {
  theme.setMode(theme.isDark ? 'light' : 'dark')
}

async function logout(): Promise<void> {
  try {
    await auth.logout()
    await router.replace({ name: 'login' })
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '退出登录失败')
  }
}
</script>

<template>
  <div class="shell">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none">
            <path d="M4 19V6.5L12 15l8-8.5V19" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />
          </svg>
        </span>
        <span class="brand-text">
          <strong>Mastery Lab</strong>
          <small>AI 互动学习空间</small>
        </span>
      </div>

      <nav class="nav">
        <div v-for="group in navGroups" :key="group.label" class="nav-group">
          <p class="nav-label">{{ group.label }}</p>
          <template v-for="item in group.items" :key="item.name">
            <RouterLink
              v-if="item.name !== 'admin-users' || auth.isAdmin"
              :to="item.to"
              class="nav-item"
              :class="['nav-item', { 'is-active': activeName === item.name }]"
              :aria-current="activeName === item.name ? 'page' : undefined"
            >
              <el-icon :size="16"><component :is="item.icon" /></el-icon>
              <span>{{ item.label }}</span>
            </RouterLink>
          </template>
        </div>
      </nav>

      <div class="sidebar-foot">
        <div class="status">
          <span class="status-dot" :class="{ ok: system.online, error: !system.online && !system.loading }" />
          <span class="status-text">{{ system.online ? '学习服务已连接' : system.loading ? '正在连接学习服务' : '学习服务未连接' }}</span>
        </div>
        <p class="foot-note">你的学习空间仅对本账号开放</p>
      </div>
    </aside>

    <div class="shell-main">
      <button v-if="mobileNavOpen" class="mobile-nav-backdrop" type="button" aria-label="关闭导航" @click="mobileNavOpen = false" />
      <header class="topbar">
        <div class="topbar-left">
          <button class="mobile-menu-button" type="button" :aria-label="mobileNavOpen ? '关闭导航' : '打开导航'" :aria-expanded="mobileNavOpen" @click="mobileNavOpen = !mobileNavOpen">
            <el-icon :size="18"><Close v-if="mobileNavOpen" /><Menu v-else /></el-icon>
          </button>
          <h1 class="topbar-title">{{ pageTitle }}</h1>
        </div>
        <div class="topbar-right">
          <span class="account-email">{{ auth.user?.email }}</span>
          <button class="logout-button" type="button" @click="logout">退出</button>
          <button
            class="icon-button privacy-toggle"
            :class="{ 'is-on': privacy.enabled }"
            type="button"
            :aria-pressed="privacy.enabled"
            :title="`${privacy.enabled ? '恢复显示' : '遮住整个窗口'}（${privacy.shortcutLabel}）`"
            @click="privacy.toggle()"
          >
            <el-icon :size="15"><Hide v-if="privacy.enabled" /><View v-else /></el-icon>
          </button>
          <button class="icon-button" type="button" :title="theme.isDark ? '切换到浅色主题' : '切换到深色主题'" @click="toggleTheme">
            <el-icon :size="15"><Moon v-if="!theme.isDark" /><Sunny v-else /></el-icon>
          </button>
        </div>
      </header>

      <main class="content">
        <RouterView />
      </main>
    </div>
    <PrivacyShield />
  </div>
</template>

<style scoped>
.shell {
  display: flex;
  min-height: 100vh;
  background: var(--ml-bg);
}

/* ---------- 侧边栏 ---------- */
.sidebar {
  position: sticky;
  top: 0;
  display: flex;
  flex-direction: column;
  width: 232px;
  flex: 0 0 232px;
  height: 100vh;
  padding: 24px 14px 16px;
  background: var(--ml-bg-soft);
  border-right: 1px solid var(--ml-border);
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 2px 8px 22px;
}

.brand-mark {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 8px;
  color: var(--ml-accent);
  background: var(--ml-accent-weak);
  border: 1px solid var(--ml-border-strong);
}

.brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.25;
}

.brand-text strong {
  font-size: 14px;
  letter-spacing: -0.01em;
}

.brand-text small {
  font-size: 11.5px;
  color: var(--ml-text-3);
}

.nav {
  display: flex;
  flex-direction: column;
  gap: 18px;
  flex: 1;
}

.nav-group {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.nav-label {
  padding: 0 10px 6px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--ml-text-3);
}

.nav-item {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 10px;
  border-radius: var(--ml-radius-sm);
  color: var(--ml-text-2);
  font-size: 13.5px;
  transition: background-color 0.12s ease, color 0.12s ease;
}

.nav-item:hover {
  background: var(--ml-surface);
  color: var(--ml-text);
}

.nav-item.is-active {
  background: var(--ml-surface-2);
  color: var(--ml-text);
  font-weight: 500;
}

.nav-item.is-active::before {
  content: '';
  position: absolute;
  left: -14px;
  top: 50%;
  width: 2px;
  height: 16px;
  transform: translateY(-50%);
  background: var(--ml-accent);
  border-radius: 0 2px 2px 0;
}

.sidebar-foot {
  border-top: 1px solid var(--ml-border);
  padding: 14px 8px 0;
}

.status {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  color: var(--ml-text-2);
}

.status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--ml-text-3);
}

.status-dot.ok {
  background: var(--ml-success);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--ml-success) 18%, transparent);
}

.status-dot.error {
  background: var(--ml-danger);
}

.status-version {
  margin-left: auto;
  font-family: var(--ml-font-mono);
  font-size: 11.5px;
  color: var(--ml-text-3);
}

.foot-note {
  margin-top: 6px;
  font-size: 11.5px;
  color: var(--ml-text-3);
}

/* ---------- 主区 ---------- */
.shell-main {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-width: 0;
}

.topbar {
  position: sticky;
  top: 0;
  z-index: 10;
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 52px;
  padding: 0 40px;
  background: color-mix(in srgb, var(--ml-bg) 88%, transparent);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid var(--ml-border);
}

.topbar-left {
  display: flex;
  align-items: center;
  gap: 12px;
}

.topbar-title {
  font-size: 14px;
  font-weight: 600;
}

.topbar-divider {
  width: 1px;
  height: 14px;
  background: var(--ml-border-strong);
}

.topbar-hint {
  font-size: 12px;
  color: var(--ml-text-3);
  font-family: var(--ml-font-mono);
}

.topbar-right {
  display: flex;
  align-items: center;
  gap: 6px;
}

.account-email {
  max-width: 220px;
  overflow: hidden;
  color: var(--ml-text-3);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.logout-button {
  padding: 6px 9px;
  color: var(--ml-text-2);
  border: 1px solid var(--ml-border);
  border-radius: 7px;
  background: transparent;
  cursor: pointer;
  font-size: 11px;
}

.logout-button:hover {
  color: var(--ml-text);
  border-color: var(--ml-border-strong);
  background: var(--ml-surface-2);
}

.icon-link,
.icon-button {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 30px;
  padding: 0 10px;
  border-radius: var(--ml-radius-sm);
  border: 1px solid transparent;
  background: transparent;
  color: var(--ml-text-2);
  font-size: 12.5px;
  font-family: inherit;
  cursor: pointer;
  transition: background-color 0.12s ease, color 0.12s ease, border-color 0.12s ease;
}

.icon-link:hover,
.icon-button:hover {
  background: var(--ml-surface-2);
  border-color: var(--ml-border);
  color: var(--ml-text);
}

.privacy-toggle.is-on {
  color: var(--ml-accent);
  background: var(--ml-accent-weak);
  border-color: var(--ml-border-strong);
}

.content {
  flex: 1;
  overflow-x: hidden;
}

.mobile-menu-button,
.mobile-nav-backdrop {
  display: none;
}

@media (max-width: 900px) {
  .topbar {
    padding: 0 24px;
  }
}

@media (max-width: 720px) {
  .sidebar {
    position: fixed;
    left: 0;
    z-index: 32;
    width: min(82vw, 300px);
    height: 100dvh;
    transform: translateX(-105%);
    transition: transform 180ms ease;
    box-shadow: var(--ml-shadow-panel);
  }

  .shell:has(.mobile-nav-backdrop) .sidebar {
    transform: translateX(0);
  }

  .mobile-nav-backdrop {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 30;
    border: 0;
    background: rgba(15, 22, 31, 0.36);
  }

  .topbar {
    height: 56px;
    padding: 0 16px;
  }

  .mobile-menu-button {
    display: inline-grid;
    place-items: center;
    width: 38px;
    height: 38px;
    margin-left: -8px;
    border: 0;
    border-radius: var(--ml-radius);
    background: transparent;
    color: var(--ml-text-2);
  }

  .topbar-left {
    gap: 8px;
  }

  .topbar-divider,
  .topbar-hint,
  .icon-link span {
    display: none;
  }

  .topbar-right {
    gap: 2px;
  }

  .account-email { display: none; }

  .icon-link,
  .icon-button {
    width: 38px;
    justify-content: center;
    padding: 0;
  }
}

@media (prefers-reduced-motion: reduce) {
  .sidebar {
    transition: none;
  }
}
</style>
