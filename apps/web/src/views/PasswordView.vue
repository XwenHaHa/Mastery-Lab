<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'

import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const router = useRouter()
const currentPassword = ref('')
const newPassword = ref('')
const confirmation = ref('')
const busy = ref(false)
const forced = computed(() => auth.mustChangePassword)

async function submit(): Promise<void> {
  if (newPassword.value.length < 12) {
    ElMessage.warning('新密码至少需要 12 个字符')
    return
  }
  if (newPassword.value !== confirmation.value) {
    ElMessage.warning('两次输入的新密码不一致')
    return
  }
  busy.value = true
  try {
    await auth.changePassword(forced.value ? undefined : currentPassword.value, newPassword.value)
    ElMessage.success('密码已更新，请使用新密码重新登录')
    await router.replace({ name: 'login' })
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '密码更新失败')
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="page password-page">
    <div class="page-heading">
      <p class="eyebrow">账号安全</p>
      <h1>{{ forced ? '设置你的新密码' : '修改密码' }}</h1>
      <p>{{ forced ? '这是管理员提供的一次性密码。请先设置个人密码，再进入学习空间。' : '定期更新密码，并避免在其他网站重复使用。' }}</p>
    </div>
    <form class="password-form" @submit.prevent="submit">
      <label v-if="!forced" for="current-password">当前密码</label>
      <el-input v-if="!forced" id="current-password" v-model="currentPassword" type="password" autocomplete="current-password" show-password required />
      <label for="new-password">新密码</label>
      <el-input id="new-password" v-model="newPassword" type="password" autocomplete="new-password" show-password minlength="12" required />
      <span class="field-hint">至少 12 个字符。</span>
      <label for="confirm-password">确认新密码</label>
      <el-input id="confirm-password" v-model="confirmation" type="password" autocomplete="new-password" show-password required />
      <el-button type="primary" native-type="submit" :loading="busy">更新密码并重新登录</el-button>
    </form>
  </section>
</template>

<style scoped>
.password-page { max-width: 680px; }
.page-heading { margin-bottom: 26px; }
.eyebrow { margin: 0 0 8px; color: var(--ml-accent); font-size: 11px; font-weight: 700; letter-spacing: .08em; }
.page-heading h1 { margin: 0; color: var(--ml-text); font-size: 26px; letter-spacing: -.03em; }
.page-heading > p:last-child { max-width: 560px; color: var(--ml-text-3); line-height: 1.7; }
.password-form { display: grid; gap: 10px; max-width: 460px; padding: 26px; background: var(--ml-surface); border: 1px solid var(--ml-border); border-radius: 12px; }
.password-form label { margin-top: 10px; color: var(--ml-text-2); font-size: 12px; font-weight: 600; }
.password-form .el-button { justify-self: start; margin-top: 18px; }
.field-hint { color: var(--ml-text-3); font-size: 11px; }
</style>
