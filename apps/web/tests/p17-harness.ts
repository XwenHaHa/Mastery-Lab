import { createApp, h, reactive } from 'vue'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter, RouterView } from 'vue-router'
import CourseDetailView from '../src/views/CourseDetailView.vue'
import ClassroomView from '../src/views/ClassroomView.vue'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import 'katex/dist/katex.min.css'
import '../src/styles/base.css'
import ActivityRenderer from '../src/components/ActivityRenderer.vue'
import type { CurrentActivity } from '../src/api/types'

const state = reactive({ activity: null as CurrentActivity | null, draft: '', disabled: false, submissions: [] as string[], regenerations: 0 })
Object.assign(window, { p17: state })
const view = new URLSearchParams(location.search).get('view')
const router = createRouter({ history: createMemoryHistory(), routes: [
  { path: '/courses/:id', name: 'course-detail', component: CourseDetailView },
  { path: '/courses/:id/classroom', name: 'classroom', component: ClassroomView },
] })
await router.push(view === 'classroom' ? '/courses/7/classroom?point=11' : '/courses/7')
Object.assign(window, { p17router: router })
createApp({ render: () => view ? h(RouterView) : state.activity ? h(ActivityRenderer, {
  key: state.activity.id, activity: state.activity, courseId: 7, modelValue: state.draft, disabled: state.disabled,
  'onUpdate:modelValue': (value: string) => { state.draft = value },
  onSubmit: (value: string) => { state.submissions.push(value) },
  onRegenerate: () => { state.regenerations++ },
}) : h('p', 'Waiting for test fixture') }).use(createPinia()).use(router).use(ElementPlus).mount('#app')
