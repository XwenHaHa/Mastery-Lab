import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'

import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import 'katex/dist/katex.min.css'
import '@/styles/base.css'

import App from './App.vue'
import router from './router'
import { useThemeStore } from './stores/theme'
import { useAuthStore } from './stores/auth'

const app = createApp(App)

const pinia = createPinia()
app.use(pinia)
app.use(router)
app.use(ElementPlus, { locale: zhCn })

window.addEventListener('mastery:unauthorized', () => {
  useAuthStore(pinia).clear()
  if (router.currentRoute.value.name !== 'login') void router.replace({ name: 'login' })
})

// 主题在挂载前应用，避免首屏闪白
useThemeStore().init()

app.mount('#app')
