import { createRouter, createWebHistory } from 'vue-router'

import { authApi } from '@/api'
import AppShell from '@/layouts/AppShell.vue'
import { useAuthStore } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { title: '登录' },
    },
    {
      path: '/setup',
      name: 'setup',
      component: () => import('@/views/SetupView.vue'),
      meta: { title: '创建管理员' },
    },
    {
      path: '/',
      component: AppShell,
      children: [
        {
          path: '',
          name: 'dashboard',
          component: () => import('@/views/DashboardView.vue'),
          meta: { title: '学习首页' },
        },
        {
          path: 'courses',
          name: 'courses',
          component: () => import('@/views/CoursesView.vue'),
          meta: { title: '我的课程' },
        },
        {
          path: 'learning',
          name: 'learning',
          component: () => import('@/views/LearningView.vue'),
          meta: { title: '学习记录与报告' },
        },
        {
          path: 'learning/mistakes',
          name: 'mistakes',
          component: () => import('@/views/MistakesView.vue'),
          meta: { title: '错题与薄弱点' },
        },
        {
          path: 'courses/import',
          name: 'course-import',
          component: () => import('@/views/CourseImportView.vue'),
          meta: { title: '导入教材' },
        },
        {
          path: 'courses/:id(\\d+)',
          name: 'course-detail',
          component: () => import('@/views/CourseDetailView.vue'),
          meta: { title: '课程详情' },
        },
        {
          path: 'models',
          name: 'models',
          component: () => import('@/views/ModelsView.vue'),
          meta: { title: '模型配置' },
        },
        {
          path: 'settings',
          name: 'settings',
          component: () => import('@/views/SettingsView.vue'),
          meta: { title: '设置' },
        },
        {
          path: 'account/password',
          name: 'account-password',
          component: () => import('@/views/PasswordView.vue'),
          meta: { title: '修改密码' },
        },
        {
          path: 'admin/users',
          name: 'admin-users',
          component: () => import('@/views/UserManagementView.vue'),
          meta: { title: '用户管理', adminOnly: true },
        },
      ],
    },
    {
      path: '/courses/:id(\\d+)/classroom',
      name: 'classroom',
      component: () => import('@/views/ClassroomView.vue'),
      meta: { title: 'AI 学习教室' },
    },
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('@/views/NotFoundView.vue'),
      meta: { title: '页面不存在' },
    },
  ],
})

router.afterEach((to) => {
  const title = typeof to.meta.title === 'string' ? to.meta.title : ''
  document.title = title ? `${title} · Mastery Lab` : 'Mastery Lab'
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  await auth.initialize()
  if (!auth.user) {
    try {
      const setup = await authApi.setupStatus()
      if (setup.setupRequired && to.name !== 'setup') return { name: 'setup' }
      if (!setup.setupRequired && to.name === 'setup') return { name: 'login' }
    } catch {
      if (to.name === 'setup') return { name: 'login' }
    }
  }
  if (to.name === 'setup' && auth.user) return { name: 'dashboard' }
  if (to.name === 'setup') return true
  if (to.name === 'login') {
    if (auth.user) return auth.mustChangePassword ? { name: 'account-password' } : { name: 'dashboard' }
    return true
  }
  if (!auth.user) return { name: 'login', query: { next: to.fullPath } }
  if (auth.mustChangePassword && to.name !== 'account-password') return { name: 'account-password' }
  if (to.meta.adminOnly && !auth.isAdmin) return { name: 'dashboard' }
  return true
})

export default router
