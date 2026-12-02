<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { authApi, type AuthUser } from '@/api'
import { useAuthStore } from '@/stores/auth'

const auth = useAuthStore()
const users = ref<AuthUser[]>([])
const email = ref('')
const role = ref<'user' | 'admin'>('user')
const temporaryPassword = ref('')
const busy = ref(false)

async function loadUsers(): Promise<void> {
  users.value = await authApi.listUsers()
}

async function createUser(): Promise<void> {
  busy.value = true
  temporaryPassword.value = ''
  try {
    const result = await authApi.createUser(email.value.trim(), role.value)
    temporaryPassword.value = result.temporaryPassword
    email.value = ''
    await loadUsers()
    ElMessage.success('账号已创建，请通过安全渠道交付临时密码')
  } catch (error) {
    ElMessage.error(error instanceof Error ? error.message : '创建账号失败')
  } finally {
    busy.value = false
  }
}

async function disableUser(user: AuthUser): Promise<void> {
  try {
    await ElMessageBox.confirm(`停用 ${user.email} 后，该账号的登录会立即失效。`, '确认停用账号', { type: 'warning' })
    await authApi.disableUser(user.id)
    await loadUsers()
    ElMessage.success('账号已停用')
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(error instanceof Error ? error.message : '停用账号失败')
  }
}

async function resetPassword(user: AuthUser): Promise<void> {
  try {
    await ElMessageBox.confirm(`为 ${user.email} 生成新的一次性密码，并立即撤销其现有会话。`, '重置用户密码', { type: 'warning' })
    const result = await authApi.resetPassword(user.id)
    temporaryPassword.value = result.temporaryPassword
    await loadUsers()
    ElMessage.success('临时密码已生成，请通过安全渠道交付')
  } catch (error) {
    if (error !== 'cancel' && error !== 'close') ElMessage.error(error instanceof Error ? error.message : '重置密码失败')
  }
}

async function copyTemporaryPassword(): Promise<void> {
  await navigator.clipboard.writeText(temporaryPassword.value)
  ElMessage.success('临时密码已复制；请勿通过不安全渠道发送')
}

onMounted(() => void loadUsers().catch((error: unknown) => ElMessage.error(error instanceof Error ? error.message : '读取用户失败')))
</script>

<template>
  <section class="page users-page">
    <header class="page-heading">
      <div><p class="eyebrow">工作空间</p><h1>用户管理</h1></div>
      <span class="user-count">{{ users.length }} 个账号</span>
    </header>

    <section class="invite-panel">
      <div class="section-heading"><div><h2>邀请一位学习者</h2><p>创建后生成一次性临时密码；首次登录时必须更改。</p></div></div>
      <form class="invite-form" @submit.prevent="createUser">
        <el-input v-model="email" type="email" autocomplete="off" placeholder="name@example.com" maxlength="254" required />
        <el-select v-model="role" aria-label="账号角色"><el-option label="学习者" value="user" /><el-option label="管理员" value="admin" /></el-select>
        <el-button type="primary" native-type="submit" :loading="busy">创建账号</el-button>
      </form>
      <div v-if="temporaryPassword" class="temporary-password" role="status">
        <div><strong>临时密码（仅显示本次）</strong><code>{{ temporaryPassword }}</code></div>
        <el-button size="small" @click="copyTemporaryPassword">复制</el-button>
      </div>
    </section>

    <section class="user-list" aria-labelledby="user-list-title">
      <div class="section-heading"><div><h2 id="user-list-title">现有账号</h2><p>停用账号会立即撤销其全部登录会话。</p></div></div>
      <div v-for="user in users" :key="user.id" class="user-row">
        <div class="user-avatar" aria-hidden="true">{{ user.email.slice(0, 1).toUpperCase() }}</div>
        <div class="user-info"><strong>{{ user.email }}</strong><span>{{ user.role === 'admin' ? '管理员' : '学习者' }} · {{ user.isActive ? '已启用' : '已停用' }}</span></div>
        <div v-if="user.id !== auth.user?.id" class="user-actions">
          <el-button text @click="resetPassword(user)">重置密码</el-button>
          <el-button v-if="user.isActive" text type="danger" @click="disableUser(user)">停用</el-button>
        </div>
        <span v-else class="current-user-label">{{ user.id === auth.user?.id ? '当前账号' : '—' }}</span>
      </div>
      <el-empty v-if="users.length === 0" description="暂无用户" />
    </section>
  </section>
</template>

<style scoped>
.users-page { max-width: 920px; }
.page-heading { display: flex; align-items: end; justify-content: space-between; margin-bottom: 24px; }
.eyebrow { margin: 0 0 8px; color: var(--ml-accent); font-size: 11px; font-weight: 700; letter-spacing: .08em; }
.page-heading h1 { margin: 0; color: var(--ml-text); font-size: 27px; letter-spacing: -.035em; }
.user-count { color: var(--ml-text-3); font-size: 12px; }
.invite-panel, .user-list { padding: 22px 24px; background: var(--ml-surface); border: 1px solid var(--ml-border); border-radius: 12px; }
.user-list { margin-top: 18px; }
.section-heading { margin-bottom: 18px; }
.section-heading h2 { margin: 0; color: var(--ml-text); font-size: 15px; font-weight: 650; }
.section-heading p { margin: 6px 0 0; color: var(--ml-text-3); font-size: 12px; }
.invite-form { display: grid; grid-template-columns: minmax(180px, 1fr) 150px auto; gap: 10px; }
.temporary-password { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-top: 16px; padding: 14px; border: 1px solid color-mix(in srgb, var(--ml-accent) 35%, transparent); border-radius: 8px; background: var(--ml-accent-weak); }
.temporary-password div { display: grid; gap: 7px; }
.temporary-password strong { color: var(--ml-text-2); font-size: 11px; }
.temporary-password code { color: var(--ml-text); font-size: 13px; overflow-wrap: anywhere; }
.user-row { display: flex; align-items: center; gap: 12px; padding: 13px 0; border-top: 1px solid var(--ml-border); }
.user-avatar { display: grid; width: 34px; height: 34px; flex: 0 0 34px; place-items: center; color: var(--ml-accent); background: var(--ml-accent-weak); border-radius: 50%; font-size: 13px; font-weight: 700; }
.user-info { display: grid; flex: 1; gap: 4px; min-width: 0; }
.user-info strong { overflow: hidden; color: var(--ml-text); font-size: 13px; text-overflow: ellipsis; }
.user-info span, .current-user-label { color: var(--ml-text-3); font-size: 11px; }
.user-actions { display: flex; align-items: center; gap: 3px; }
@media (max-width: 680px) { .invite-form { grid-template-columns: 1fr; } .invite-form .el-button { justify-self: start; } .invite-panel, .user-list { padding: 18px; } }
</style>
