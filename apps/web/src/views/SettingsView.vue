<script setup lang="ts">
import { computed } from 'vue'
import { Hide, Monitor, Moon, Refresh, Sunny, TopRight } from '@element-plus/icons-vue'

import { useSystemStore } from '@/stores/system'
import { useThemeStore, type ThemeMode } from '@/stores/theme'
import { SHORTCUT_PRESETS, usePrivacyStore } from '@/stores/privacy'

const theme = useThemeStore()
const privacy = usePrivacyStore()
const system = useSystemStore()

const themeOptions: { value: ThemeMode; label: string; icon: typeof Moon }[] = [
  { value: 'light', label: '浅色', icon: Sunny },
  { value: 'dark', label: '深色', icon: Moon },
  { value: 'system', label: '跟随系统', icon: Monitor },
]

const schemeText = computed(() => {
  const scheme = system.health?.security.secretScheme
  if (scheme === 'windows-dpapi') return 'Windows DPAPI（绑定当前 Windows 用户）'
  if (scheme === 'fernet-local-key') return '本地主密钥文件（data/secrets/master.key）'
  return '—'
})

const rows = computed(() => [
  { label: '数据目录', value: system.health?.paths.dataDir ?? '受保护' },
  { label: '数据库文件', value: system.health?.database.path ?? '受保护' },
  { label: '上传目录', value: system.health?.paths.uploadsDir ?? '受保护' },
  { label: '密钥保护方式', value: schemeText.value },
])

// 开发态前端在 5173、后端在 8000，需要绝对地址；部署后站点与 API 同源，用 location.origin，
// 避免浏览器把 127.0.0.1 解析到访问者自己的电脑。
const devApiBase = 'http://127.0.0.1:8000'
const origin = computed(() => window.location.origin)
const apiAddress = computed(() => (import.meta.env.DEV ? `${devApiBase}/api/v1` : `${origin.value}/api/v1`))
const serviceNote = computed(() => (import.meta.env.DEV ? '本地开发进程，后端仅监听 127.0.0.1' : '由本机反向代理转发到后端进程'))

function openDocs(): void {
  const url = import.meta.env.DEV ? `${devApiBase}/docs` : `${origin.value}/docs`
  window.open(url, '_blank', 'noreferrer')
}

function onShortcutChange(value: unknown): void {
  if (typeof value === 'string') privacy.setShortcut(value)
}

function onPeekChange(value: unknown): void {
  privacy.setPeekOnHover(Boolean(value))
}
</script>

<template>
  <div class="ml-page">
    <div class="ml-page-head">
      <div>
        <h2 class="ml-page-title">设置</h2>
      <p class="ml-page-desc">
          这里管理你的偏好与运行信息。课程、教材和学习记录归当前账号所有；
          模型请求发往你在「模型配置」里填写的接口地址。
        </p>
      </div>
      <el-button :icon="Refresh" :loading="system.loading" @click="system.refresh()">重新检测</el-button>
    </div>

    <section class="ml-section">
      <div class="ml-section-head">
        <h3 class="ml-section-title">外观</h3>
        <span class="ml-section-note">默认浅色，可切换深色或跟随系统</span>
      </div>
      <div class="theme-picker">
        <button
          v-for="option in themeOptions"
          :key="option.value"
          type="button"
          class="theme-option"
          :class="{ active: theme.mode === option.value }"
          @click="theme.setMode(option.value)"
        >
          <el-icon :size="16"><component :is="option.icon" /></el-icon>
          <span>{{ option.label }}</span>
        </button>
      </div>
    </section>

    <section class="ml-section">
      <div class="ml-section-head">
        <h3 class="ml-section-title">隐私遮罩</h3>
        <span class="ml-section-note">防窥屏 · 覆盖整个窗口</span>
      </div>

      <div class="privacy-row">
        <div class="privacy-copy">
          <p class="privacy-label">快速遮住内容</p>
          <p class="privacy-hint">
            按 <kbd>{{ privacy.shortcutLabel }}</kbd> 或点右上角的「眼睛」按钮，可以把整个窗口模糊盖住；
            再按一次或按 Esc 恢复。所有页面（包括课堂）全局生效，覆盖侧栏、正文、弹窗和 PDF 大图，切换页面仍保持遮挡。
          </p>
        </div>
        <el-button type="primary" plain :icon="Hide" @click="privacy.conceal()">立即遮住</el-button>
      </div>

      <div class="privacy-row">
        <div class="privacy-copy">
          <p class="privacy-label">快捷键</p>
          <p class="privacy-hint">默认 Ctrl + Shift + H（Ctrl + H 已被浏览器用于历史记录）。与其他软件冲突时换一个。</p>
        </div>
        <el-select :model-value="privacy.shortcut" style="width: 210px" @update:model-value="onShortcutChange">
          <el-option v-for="preset in SHORTCUT_PRESETS" :key="preset.value" :label="preset.label" :value="preset.value" />
        </el-select>
      </div>

      <div class="privacy-row">
        <div class="privacy-copy">
          <p class="privacy-label">移入临时查看</p>
          <p class="privacy-hint">打开后鼠标移到页面中间临时查看，移到边缘或底部控制栏恢复遮挡。控制栏始终可见；关掉这个开关只停止临时查看，不会解除遮罩。</p>
        </div>
        <el-switch :model-value="privacy.peekOnHover" @update:model-value="onPeekChange" />
      </div>
    </section>

    <section class="ml-section">
      <div class="ml-section-head">
        <h3 class="ml-section-title">本地数据</h3>
        <span class="ml-section-note">来自 /api/v1/health</span>
      </div>
      <dl class="kv">
        <div v-for="row in rows" :key="row.label" class="kv-row">
          <dt>{{ row.label }}</dt>
          <dd class="ml-mono">{{ row.value }}</dd>
        </div>
      </dl>
      <p class="hint">
        API Key 加密后写入 SQLite，解密只发生在后端进程内；浏览器只显示固定掩码，不显示密钥字符。
        换一台机器或换一个 Windows 用户，旧密文将无法解开，需要重新填写。
      </p>
    </section>

    <section class="ml-section">
      <div class="ml-section-head">
        <h3 class="ml-section-title">服务</h3>
        <span class="ml-section-note">{{ serviceNote }}</span>
      </div>
      <dl class="kv">
        <div class="kv-row">
          <dt>后端状态</dt>
          <dd>{{ system.statusLabel }}<span v-if="system.error" class="error-text"> · {{ system.error }}</span></dd>
        </div>
        <div class="kv-row">
          <dt>API 地址</dt>
          <dd class="ml-mono">{{ apiAddress }}</dd>
        </div>
        <div class="kv-row">
          <dt>前端地址</dt>
          <dd class="ml-mono">{{ origin }}</dd>
        </div>
        <div class="kv-row">
          <dt>接口文档</dt>
          <dd>
            <el-button link type="primary" :icon="TopRight" @click="openDocs">打开 Swagger UI</el-button>
          </dd>
        </div>
      </dl>
    </section>

    <section class="ml-section">
      <div class="ml-section-head">
        <h3 class="ml-section-title">关于</h3>
      </div>
      <dl class="kv">
        <div class="kv-row">
          <dt>版本</dt>
          <dd>{{ system.health?.app ?? 'Mastery Lab API' }} v{{ system.health?.version ?? '0.1.0' }}</dd>
        </div>
        <div class="kv-row">
          <dt>当前阶段</dt>
          <dd>P1.3 · AI 学习教室（教学状态机在 P1.4，代码执行在 P2）</dd>
        </div>
        <div class="kv-row">
          <dt>技术栈</dt>
          <dd>Vue 3 + Vite + Element Plus / FastAPI + SQLAlchemy + SQLite</dd>
        </div>
        <div class="kv-row">
          <dt>运行环境</dt>
          <dd>Python {{ system.health?.runtime.python ?? '—' }} · {{ system.health?.runtime.platform ?? '—' }}</dd>
        </div>
      </dl>
    </section>
  </div>
</template>

<style scoped>
.theme-picker {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.theme-option {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 120px;
  padding: 10px 14px;
  border-radius: var(--ml-radius);
  border: 1px solid var(--ml-border);
  background: var(--ml-bg-soft);
  color: var(--ml-text-2);
  font-family: inherit;
  font-size: 13px;
  cursor: pointer;
  transition: border-color 0.12s ease, color 0.12s ease, background-color 0.12s ease;
}

.theme-option:hover {
  border-color: var(--ml-border-strong);
  color: var(--ml-text);
}

.theme-option.active {
  border-color: color-mix(in srgb, var(--ml-accent) 60%, var(--ml-border));
  background: var(--ml-accent-weak);
  color: var(--ml-text);
}

.privacy-row {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 24px;
  padding: 12px 0;
  border-bottom: 1px solid var(--ml-border);
}

.privacy-row:last-of-type {
  border-bottom: 0;
  padding-bottom: 0;
}

.privacy-copy {
  min-width: 0;
}

.privacy-label {
  font-size: 13px;
  font-weight: 500;
  color: var(--ml-text);
}

.privacy-hint {
  margin-top: 4px;
  max-width: 62ch;
  font-size: 12.5px;
  line-height: 1.65;
  color: var(--ml-text-3);
}

.privacy-hint kbd {
  padding: 1px 5px;
  border-radius: 5px;
  border: 1px solid var(--ml-border);
  background: var(--ml-surface-2);
  color: var(--ml-text);
  font-family: var(--ml-font-mono);
  font-size: 11.5px;
}

.kv {
  margin: 0;
  display: grid;
  grid-template-columns: 160px minmax(0, 1fr);
  row-gap: 10px;
  column-gap: 20px;
}

.kv-row {
  display: contents;
}

.kv dt {
  font-size: 12.5px;
  color: var(--ml-text-3);
}

.kv dd {
  margin: 0;
  font-size: 12.5px;
  color: var(--ml-text-2);
  word-break: break-all;
}

.hint {
  margin-top: 14px;
  font-size: 12.5px;
  color: var(--ml-text-3);
  max-width: 72ch;
  line-height: 1.7;
}

.error-text {
  color: var(--ml-danger);
}
</style>
