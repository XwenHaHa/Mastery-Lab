<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowRight, Notebook, Reading, UploadFilled } from '@element-plus/icons-vue'

import { learningApi } from '@/api'
import type { ArchiveOverview, ResumeInfo } from '@/api/types'
import { useModelStore } from '@/stores/models'
import { useSystemStore } from '@/stores/system'

const system = useSystemStore()
const models = useModelStore()
const router = useRouter()
const learningOverview = ref<ArchiveOverview | null>(null)
const resume = ref<ResumeInfo | null>(null)

onMounted(() => {
  void models.load()
  if (!system.health) void system.refresh()
  void learningApi.overview().then((data) => (learningOverview.value = data)).catch(() => undefined)
  void learningApi.resume().then((data) => (resume.value = data)).catch(() => undefined)
})

function formatDuration(seconds: number): string {
  const value = Math.max(0, Math.round(seconds || 0))
  const hours = Math.floor(value / 3600)
  const minutes = Math.floor((value % 3600) / 60)
  if (hours) return `${hours} 小时 ${minutes} 分`
  if (minutes) return `${minutes} 分钟`
  return `${value} 秒`
}

const learningStats = computed(() => {
  const data = learningOverview.value
  if (!data) return []
  return [
    { label: '累计有效学习', value: formatDuration(data.effectiveSeconds), note: `${data.activityCount} 次学习活动` },
    { label: '已完成知识点', value: String(data.completedPoints), note: `共 ${data.totalPoints} 个` },
    { label: '待复习', value: String(data.needsReviewPoints), note: '来自验证失败或反复出错' },
    { label: '本周学习', value: formatDuration(data.week.effectiveSeconds), note: `完成 ${data.week.completedPoints} 个知识点` },
  ]
})

const stageText: Record<string, string> = {
  TEACH: '讲解',
  DEMO: '演示',
  CHECK: '理解检查',
  PAIR: '陪练',
  VERIFY: '独立验证',
  NEXT: '已完成',
}

function stageLabel(stage: string): string {
  return stageText[stage] ?? stage
}

function goResume(): void {
  if (!resume.value) {
    void router.push({ name: 'learning' })
    return
  }
  void router.push({
    name: 'classroom',
    params: { id: resume.value.courseId },
    query: { point: String(resume.value.knowledgePointId), resume: '1' },
  })
}

</script>

<template>
  <div class="ml-page dashboard-page">
    <header class="welcome-head">
      <div>
        <p class="welcome-eyebrow">MASTERY LAB · 学习空间</p>
        <h2 class="welcome-title">今天，想从哪里开始？</h2>
        <p class="welcome-copy">把学习资料交给 AI 老师，按自己的节奏理解、练习并掌握新知识。</p>
      </div>
      <el-button text @click="router.push({ name: 'settings' })">学习空间设置</el-button>
    </header>

    <section class="teacher-panel" aria-labelledby="teacher-title">
      <div class="teacher-copy">
        <span class="teacher-kicker">你的 AI 主讲老师</span>
        <h3 id="teacher-title">从听懂开始，逐步学会</h3>
        <p>老师会先讲解和演示，再陪你练习；每次聚焦一个知识点，并记录真实的学习进度。</p>
        <div class="teacher-actions">
          <el-button v-if="resume" type="primary" :icon="ArrowRight" @click="goResume">继续上次学习</el-button>
          <el-button v-else type="primary" :icon="Reading" @click="router.push({ name: 'courses' })">浏览我的课程</el-button>
          <el-button :icon="UploadFilled" @click="router.push({ name: 'course-import' })">导入学习资料</el-button>
        </div>
        <button v-if="!models.count" class="model-note" type="button" @click="router.push({ name: 'models' })">
          添加 AI 模型后即可开始互动教学 <el-icon><ArrowRight /></el-icon>
        </button>
        <p v-else class="model-ready"><span class="ready-dot" />AI 老师已就绪 · {{ models.defaultConfig?.name || models.defaultConfig?.modelName || '模型已配置' }}</p>
      </div>
      <div class="teacher-mark" aria-hidden="true">
        <span class="teacher-orbit orbit-one" />
        <span class="teacher-orbit orbit-two" />
        <span class="teacher-symbol"><el-icon><Notebook /></el-icon></span>
      </div>
    </section>

    <section v-if="resume" class="resume-section">
      <div class="section-heading">
        <div><h3>接着上次的进度</h3><p>回到离开时的知识点，继续你的学习旅程。</p></div>
        <button type="button" class="link-button" @click="router.push({ name: 'learning' })">查看学习记录</button>
      </div>
      <button type="button" class="resume-card" @click="goResume">
        <span class="resume-icon"><el-icon><Reading /></el-icon></span>
        <span class="resume-copy">
          <span class="resume-kicker">{{ resume.courseTitle }}</span>
          <strong>{{ resume.knowledgePointTitle }}</strong>
          <span class="resume-note">{{ resume.chapterTitle || '课程学习' }} · {{ stageLabel(resume.currentStage) }}<template v-if="resume.hasDraft"> · 有未提交草稿</template></span>
        </span>
        <el-icon class="resume-arrow"><ArrowRight /></el-icon>
      </button>
    </section>

    <section class="learning-section">
      <div class="section-heading">
        <div><h3>我的学习</h3><p>根据你的实际学习记录持续更新。</p></div>
        <button type="button" class="link-button" @click="router.push({ name: 'learning' })">学习记录与报告 <el-icon><ArrowRight /></el-icon></button>
      </div>
      <div v-if="learningStats.length" class="learning-strip">
        <div v-for="item in learningStats" :key="item.label" class="learning-cell">
          <p class="stat-label">{{ item.label }}</p><p class="stat-value">{{ item.value }}</p><p class="stat-note">{{ item.note }}</p>
        </div>
      </div>
      <div v-else class="learning-empty">
        <span class="empty-icon"><el-icon><Notebook /></el-icon></span>
        <div><strong>你的学习记录会显示在这里</strong><p>完成第一节课程后，这里将汇总真实的学习时长和知识掌握情况。</p></div>
        <el-button size="small" :icon="Reading" @click="router.push({ name: 'courses' })">浏览课程</el-button>
      </div>
    </section>

    <section class="start-section">
      <div class="section-heading"><div><h3>开始一段新学习</h3><p>从课程继续，或导入一份你正在阅读的资料。</p></div></div>
      <div class="start-actions">
        <button type="button" class="start-action" @click="router.push({ name: 'courses' })">
          <span class="start-action-icon"><el-icon><Reading /></el-icon></span>
          <span><strong>浏览我的课程</strong><small>查看课程进度并进入学习教室</small></span>
          <el-icon class="start-action-arrow"><ArrowRight /></el-icon>
        </button>
        <button type="button" class="start-action" @click="router.push({ name: 'course-import' })">
          <span class="start-action-icon mint"><el-icon><UploadFilled /></el-icon></span>
          <span><strong>导入学习资料</strong><small>从教材和文档创建自己的课程</small></span>
          <el-icon class="start-action-arrow"><ArrowRight /></el-icon>
        </button>
      </div>
    </section>
  </div>
</template>

<style scoped>
.head-actions {
  display: flex;
  gap: 8px;
  flex-shrink: 0;
}

.stats,
.learning-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  border: 1px solid var(--ml-border);
  border-radius: var(--ml-radius-lg);
  background: var(--ml-bg-soft);
  overflow: hidden;
}

.learning-strip {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.learning-cell {
  padding: 14px 18px;
  border-left: 1px solid var(--ml-border);
  min-width: 0;
}

.learning-cell:first-child {
  border-left: none;
}

.resume-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 14px 16px;
  margin-bottom: 12px;
  border: 1px solid color-mix(in srgb, var(--ml-accent) 30%, transparent);
  border-radius: var(--ml-radius-lg);
  background: color-mix(in srgb, var(--ml-accent) 7%, transparent);
}

.resume-copy {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.resume-kicker {
  font-size: 11px;
  letter-spacing: 0.07em;
  text-transform: uppercase;
  color: var(--ml-text-3);
}

.resume-copy strong {
  font-size: 13.5px;
}

.resume-note {
  font-size: 12px;
  color: var(--ml-text-3);
}

.learning-empty {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 0 4px;
  font-size: 12.5px;
}

.link-button {
  padding: 0;
  border: none;
  background: none;
  color: var(--ml-accent);
  font: inherit;
  cursor: pointer;
}

.stat {
  padding: 18px 20px;
  border-left: 1px solid var(--ml-border);
  min-width: 0;
}

.stat:first-child {
  border-left: none;
}

.stat-label {
  font-size: 12px;
  color: var(--ml-text-3);
  letter-spacing: 0.02em;
}

.stat-value {
  margin-top: 6px;
  font-size: 19px;
  font-weight: 600;
  color: var(--ml-text);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.stat-note {
  margin-top: 4px;
  font-size: 12px;
  color: var(--ml-text-3);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.workflow {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 2px;
}

.workflow-item {
  display: flex;
  gap: 14px;
  padding: 12px 14px;
  border-radius: var(--ml-radius);
  transition: background-color 0.12s ease;
}

.workflow-item:hover {
  background: var(--ml-surface);
}

.workflow-step {
  font-family: var(--ml-font-mono);
  font-size: 12px;
  color: var(--ml-text-3);
  padding-top: 2px;
}

.workflow-title {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 13.5px;
  font-weight: 500;
}

.workflow-desc {
  margin-top: 2px;
  font-size: 12.5px;
  color: var(--ml-text-3);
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

.milestones {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 24px;
}

.milestone {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}

.milestone-mark {
  display: grid;
  place-items: center;
  width: 16px;
  height: 16px;
  margin-top: 3px;
  border-radius: 4px;
  border: 1px solid var(--ml-border-strong);
  font-size: 10px;
  color: var(--ml-text-3);
  flex-shrink: 0;
}

.milestone-mark.done {
  border-color: color-mix(in srgb, var(--ml-success) 50%, transparent);
  color: var(--ml-success);
  background: color-mix(in srgb, var(--ml-success) 12%, transparent);
}

.milestone-title {
  font-size: 13px;
  color: var(--ml-text);
}

.milestone-detail {
  font-size: 12px;
  color: var(--ml-text-3);
}

.dashboard-page {
  max-width: 1160px;
}

.welcome-head,
.section-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 18px;
}

.welcome-head { margin-bottom: 28px; }
.welcome-eyebrow { margin-bottom: 10px; color: var(--ml-accent); font-size: 11px; font-weight: 700; letter-spacing: .12em; }
.welcome-title { font-size: 30px; letter-spacing: -.03em; }
.welcome-copy { margin-top: 9px; color: var(--ml-text-2); font-size: 14px; }

.teacher-panel {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 250px;
  margin-bottom: 34px;
  padding: 34px 42px;
  overflow: hidden;
  border: 1px solid color-mix(in srgb, var(--ml-accent) 18%, var(--ml-border));
  border-radius: var(--ml-radius-xl);
  background: linear-gradient(108deg, color-mix(in srgb, var(--ml-accent) 7%, var(--ml-surface)), var(--ml-surface) 72%);
}
.teacher-copy { position: relative; z-index: 1; max-width: 600px; }
.teacher-kicker { display: inline-block; margin-bottom: 12px; color: var(--ml-accent); font-size: 12px; font-weight: 650; }
.teacher-copy h3 { font-size: 24px; letter-spacing: -.02em; }
.teacher-copy > p:not(.model-ready) { max-width: 54ch; margin-top: 10px; color: var(--ml-text-2); line-height: 1.8; }
.teacher-actions { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 22px; }
.model-note, .model-ready { display: inline-flex; align-items: center; gap: 6px; margin-top: 17px; color: var(--ml-text-3); font-size: 12px; }
.model-note { padding: 0; border: 0; background: transparent; color: var(--ml-accent); cursor: pointer; }
.ready-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--ml-success); }

.teacher-mark { position: relative; display: grid; place-items: center; width: 230px; height: 190px; margin: 0 20px 0 30px; color: var(--ml-accent); }
.teacher-symbol { display: grid; place-items: center; width: 86px; height: 86px; border: 1px solid color-mix(in srgb, var(--ml-accent) 28%, var(--ml-border)); border-radius: 28px; background: var(--ml-surface); box-shadow: var(--ml-shadow-panel); font-size: 34px; }
.teacher-orbit { position: absolute; width: 146px; height: 146px; border: 1px solid color-mix(in srgb, var(--ml-accent) 22%, transparent); border-radius: 50%; }
.orbit-two { width: 202px; height: 202px; opacity: .55; }

.resume-section, .learning-section, .start-section { margin-top: 32px; }
.section-heading { margin-bottom: 14px; }
.section-heading h3 { font-size: 17px; }
.section-heading p { margin-top: 4px; color: var(--ml-text-3); font-size: 12.5px; }
.link-button { display: inline-flex; align-items: center; gap: 4px; padding: 2px 0; border: 0; background: transparent; color: var(--ml-accent); font: inherit; font-size: 12.5px; cursor: pointer; }

.resume-card { width: 100%; justify-content: flex-start; gap: 16px; padding: 17px 20px; border: 1px solid var(--ml-border); background: var(--ml-surface); color: var(--ml-text); text-align: left; cursor: pointer; transition: border-color 140ms ease, background-color 140ms ease; }
.resume-card:hover, .start-action:hover { border-color: color-mix(in srgb, var(--ml-accent) 42%, var(--ml-border)); background: color-mix(in srgb, var(--ml-accent) 3%, var(--ml-surface)); }
.resume-icon, .start-action-icon, .empty-icon { display: grid; place-items: center; width: 42px; height: 42px; flex: 0 0 42px; border-radius: 12px; background: var(--ml-accent-weak); color: var(--ml-accent); font-size: 18px; }
.resume-copy { display: flex; flex: 1; flex-direction: column; gap: 3px; min-width: 0; }
.resume-kicker, .resume-note { color: var(--ml-text-3); font-size: 12px; }
.resume-copy strong { overflow: hidden; font-size: 14px; text-overflow: ellipsis; white-space: nowrap; }
.resume-arrow, .start-action-arrow { color: var(--ml-text-3); }

.learning-strip { grid-template-columns: repeat(4, minmax(0, 1fr)); background: var(--ml-surface); }
.learning-cell { padding: 17px 20px; }
.stat-label, .stat-note { color: var(--ml-text-3); font-size: 12px; }
.stat-value { margin: 7px 0 3px; color: var(--ml-text); font-size: 20px; font-weight: 650; }
.learning-empty { justify-content: flex-start; gap: 14px; padding: 18px; border: 1px dashed var(--ml-border-strong); border-radius: var(--ml-radius-lg); background: var(--ml-bg-soft); }
.learning-empty > div { flex: 1; }
.learning-empty strong { font-size: 13px; }
.learning-empty p { margin-top: 4px; color: var(--ml-text-3); font-size: 12px; }
.empty-icon { width: 38px; height: 38px; flex-basis: 38px; }

.start-actions { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.start-action { display: flex; align-items: center; gap: 13px; min-width: 0; padding: 16px; border: 1px solid var(--ml-border); border-radius: var(--ml-radius-lg); background: var(--ml-surface); color: var(--ml-text); text-align: left; cursor: pointer; transition: border-color 140ms ease, background-color 140ms ease; }
.start-action > span:nth-child(2) { display: grid; flex: 1; gap: 4px; }
.start-action strong { font-size: 13px; }
.start-action small { color: var(--ml-text-3); font-size: 11.5px; }
.start-action-icon.mint { background: color-mix(in srgb, var(--ml-success) 11%, var(--ml-surface)); color: var(--ml-success); }

@media (max-width: 900px) {
  .teacher-panel { padding: 30px; }
  .teacher-mark { width: 170px; margin-right: 4px; }
}

@media (max-width: 640px) {
  .welcome-head { align-items: flex-start; flex-direction: column; margin-bottom: 20px; }
  .welcome-title { font-size: 25px; }
  .teacher-panel { min-height: auto; margin-bottom: 28px; padding: 24px 20px; }
  .teacher-copy h3 { font-size: 21px; }
  .teacher-mark { display: none; }
  .teacher-actions { align-items: stretch; }
  .teacher-actions .el-button { margin-left: 0; }
  .resume-section, .learning-section, .start-section { margin-top: 26px; }
  .learning-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .learning-cell:nth-child(3) { border-left: 0; }
  .learning-cell:nth-child(n + 3) { border-top: 1px solid var(--ml-border); }
  .learning-empty { align-items: flex-start; flex-wrap: wrap; }
  .learning-empty .el-button { margin-left: 52px; }
  .start-actions { grid-template-columns: 1fr; }
  .section-heading { align-items: flex-start; }
}

@media (prefers-reduced-motion: reduce) {
  .resume-card, .start-action { transition: none; }
}
</style>
