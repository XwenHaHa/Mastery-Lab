import { apiBase, ApiError, getCsrfHeaders, request } from './client'
import { sourceDocumentQuery } from '@/utils/sourceDocument'
import type {
  Chapter,
  ChapterPointOrder,
  ClassroomContext,
  ClassroomSession,
  CourseDetail,
  CourseProgress,
  CourseSort,
  CourseSummary,
  SourceDocumentPage, PdfPageReview, PdfPageChoice, SourceVisionAnalysis,
  SourceDocumentQuery, DiagramPayload,
  HealthPayload,
  KnowledgePointDetail,
  KnowledgePointSummary,
  LearningStatus,
  ModelConfig,
  ModelConfigCreatePayload,
  ModelConfigUpdatePayload,
  ModelTestPayload,
  ModelTestResult,
  SessionOpenPayload,
  StopStreamResult,
  TeachingMeta,
  ArchiveOverview,
  BreakpointState,
  CourseLearningProgress,
  LearningActivityState,
  LearningHistoryDetail,
  LearningHistoryPage,
  LearningReport,
  MasteryOverview,
  MaterialAsset,
  VisionAnalysis,
  MistakeDetail,
  MistakePage,
  MistakeRecord,
  ResumeInfo,
} from './types'

export const systemApi = {
  health: () => request<HealthPayload>('/health'),
  teachingMeta: () => request<TeachingMeta>('/meta/teaching'),
}

export interface AuthUser {
  id: number
  email: string
  role: 'admin' | 'user'
  isActive: boolean
  mustChangePassword: boolean
  createdAt: string | null
}

export interface AuthSessionPayload {
  user: AuthUser | null
  csrfToken: string | null
}

export interface AuthSetupStatus {
  setupRequired: boolean
  setupEnabled: boolean
}

export const authApi = {
  session: () => request<AuthSessionPayload>('/auth/session'),
  setupStatus: () => request<AuthSetupStatus>('/auth/setup-status'),
  setup: (email: string, password: string, setupToken: string) =>
    request<{ user: AuthUser }>('/auth/setup', {
      method: 'POST',
      body: JSON.stringify({ email, password, setupToken }),
    }),
  login: (email: string, password: string) =>
    request<AuthSessionPayload>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  logout: () => request<null>('/auth/logout', { method: 'POST' }),
  changePassword: (currentPassword: string | undefined, newPassword: string) =>
    request<null>('/auth/password', {
      method: 'PUT',
      body: JSON.stringify({ currentPassword, newPassword }),
    }),
  listUsers: () => request<AuthUser[]>('/auth/users'),
  createUser: (email: string, role: 'admin' | 'user') =>
    request<{ user: AuthUser; temporaryPassword: string }>('/auth/users', {
      method: 'POST',
      body: JSON.stringify({ email, role }),
    }),
  disableUser: (userId: number) =>
    request<AuthUser>(`/auth/users/${userId}/disable`, { method: 'PATCH' }),
  resetPassword: (userId: number) =>
    request<{ user: AuthUser; temporaryPassword: string }>(`/auth/users/${userId}/reset-password`, { method: 'POST' }),
}

export const modelApi = {
  list: () => request<ModelConfig[]>('/models'),
  get: (id: number) => request<ModelConfig>(`/models/${id}`),
  create: (payload: ModelConfigCreatePayload) =>
    request<ModelConfig>('/models', { method: 'POST', body: JSON.stringify(payload) }),
  update: (id: number, payload: ModelConfigUpdatePayload) =>
    request<ModelConfig>(`/models/${id}`, { method: 'PUT', body: JSON.stringify(payload) }),
  remove: (id: number) => request<null>(`/models/${id}`, { method: 'DELETE' }),
  test: (payload: ModelTestPayload) =>
    request<ModelTestResult>('/models/test', { method: 'POST', body: JSON.stringify(payload) }),
}

/**
 * 课程中心与课程详情用（P1.2）。
 * 全部走 `/courses/{courseId}/...` 的课程内路径，后端会校验被操作的章节/知识点属于该课程。
 */
export const courseLibraryApi = {
  list: (params: { q?: string; sort?: CourseSort } = {}) => {
    const search = new URLSearchParams()
    if (params.q?.trim()) search.set('q', params.q.trim())
    if (params.sort) search.set('sort', params.sort)
    const query = search.toString()
    return request<CourseSummary[]>(`/courses${query ? `?${query}` : ''}`)
  },
  detail: (courseId: number) => request<CourseDetail>(`/courses/${courseId}`),
  progress: (courseId: number) => request<CourseProgress>(`/courses/${courseId}/progress`),
  update: (
    courseId: number,
    payload: { title?: string; description?: string; icon?: string },
  ) => request<CourseDetail>(`/courses/${courseId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  remove: (courseId: number) => request<null>(`/courses/${courseId}`, { method: 'DELETE' }),

  addChapter: (courseId: number, payload: { title: string; description?: string }) =>
    request<CourseDetail>(`/courses/${courseId}/chapters`, { method: 'POST', body: JSON.stringify(payload) }),
  updateChapter: (courseId: number, chapterId: number, payload: { title?: string; description?: string }) =>
    request<CourseDetail>(`/courses/${courseId}/chapters/${chapterId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  removeChapter: (courseId: number, chapterId: number) =>
    request<CourseDetail>(`/courses/${courseId}/chapters/${chapterId}`, { method: 'DELETE' }),
  reorderChapters: (courseId: number, ids: number[]) =>
    request<CourseDetail>(`/courses/${courseId}/chapters/reorder`, {
      method: 'PATCH',
      body: JSON.stringify({ ids }),
    }),

  points: (courseId: number, params: { status?: LearningStatus; q?: string } = {}) => {
    const search = new URLSearchParams()
    if (params.status) search.set('status', params.status)
    if (params.q?.trim()) search.set('q', params.q.trim())
    const query = search.toString()
    return request<KnowledgePointSummary[]>(`/courses/${courseId}/knowledge-points${query ? `?${query}` : ''}`)
  },
  point: (pointId: number) => request<KnowledgePointDetail>(`/knowledge-points/${pointId}`),
  addPoint: (courseId: number, chapterId: number, payload: { title: string; description?: string; content?: string }) =>
    request<CourseDetail>(`/courses/${courseId}/chapters/${chapterId}/knowledge-points`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updatePoint: (
    courseId: number,
    pointId: number,
    payload: { title?: string; description?: string; content?: string },
  ) =>
    request<CourseDetail>(`/courses/${courseId}/knowledge-points/${pointId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),
  removePoint: (courseId: number, pointId: number) =>
    request<CourseDetail>(`/courses/${courseId}/knowledge-points/${pointId}`, { method: 'DELETE' }),
  reorderPoints: (courseId: number, chapterId: number, ids: number[]) =>
    request<CourseDetail>(`/courses/${courseId}/chapters/${chapterId}/knowledge-points/reorder`, {
      method: 'PATCH',
      body: JSON.stringify({ ids }),
    }),
  setPointStatus: (courseId: number, pointId: number, status: LearningStatus) =>
    request<CourseDetail>(`/courses/${courseId}/knowledge-points/${pointId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    }),
  chapters: (courseId: number) => request<Chapter[]>(`/courses/${courseId}/chapters`),
}

/** 教材导入流程用（P1.1 的扁平路径，后端继续保留；导入页还要用到草稿的增删改序） */
export const courseApi = {
  importUrl: (url: string) => request<CourseDetail>('/courses/import-url', { method: 'POST', body: JSON.stringify({ url }) }),
  sourceDocument: (courseId: number, query: SourceDocumentQuery = {}, signal?: AbortSignal) =>
    request<SourceDocumentPage>(`/courses/${courseId}/source-document${sourceDocumentQuery(query)}`, { signal }),
  diagrams: (courseId: number, signal?: AbortSignal) => request<DiagramPayload[]>(`/courses/${courseId}/diagrams`, { signal }),
  list: () => request<CourseSummary[]>('/courses'),
  detail: (id: number) => request<CourseDetail>(`/courses/${id}`),
  update: (id: number, payload: { title?: string; description?: string }) =>
    request<CourseDetail>(`/courses/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  confirm: (id: number) => request<CourseDetail>(`/courses/${id}/confirm`, { method: 'POST' }),
  remove: (id: number) => request<null>(`/courses/${id}`, { method: 'DELETE' }),

  addChapter: (courseId: number, title: string) =>
    request<CourseDetail>(`/courses/${courseId}/chapters`, {
      method: 'POST',
      body: JSON.stringify({ title }),
    }),
  updateChapter: (chapterId: number, payload: { title?: string; description?: string }) =>
    request<CourseDetail>(`/chapters/${chapterId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  removeChapter: (chapterId: number) => request<CourseDetail>(`/chapters/${chapterId}`, { method: 'DELETE' }),

  addPoint: (chapterId: number, title: string) =>
    request<CourseDetail>(`/chapters/${chapterId}/knowledge-points`, {
      method: 'POST',
      body: JSON.stringify({ title }),
    }),
  updatePoint: (pointId: number, payload: { title?: string; description?: string; content?: string }) =>
    request<CourseDetail>(`/knowledge-points/${pointId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  removePoint: (pointId: number) => request<CourseDetail>(`/knowledge-points/${pointId}`, { method: 'DELETE' }),

  reorder: (courseId: number, payload: { chapters: number[]; knowledgePoints: ChapterPointOrder[] }) =>
    request<CourseDetail>(`/courses/${courseId}/reorder`, { method: 'PATCH', body: JSON.stringify(payload) }),
}

/** 课程素材（P1.6-G / P1.7-D）：图片、音频、视频 */
export const materialApi = {
  list: (courseId: number) => request<MaterialAsset[]>(`/courses/${courseId}/materials`),
  upload: (courseId: number, file: File, caption = '') => {
    const form = new FormData()
    form.append('file', file)
    form.append('caption', caption)
    return request<MaterialAsset>(`/courses/${courseId}/materials`, { method: 'POST', body: form })
  },
  get: (courseId: number, materialId: number, signal?: AbortSignal) => request<MaterialAsset>(`/courses/${courseId}/materials/${materialId}`, { signal }),
  remove: (courseId: number, materialId: number) => request<null>(`/courses/${courseId}/materials/${materialId}`, { method: 'DELETE' }),
  analyze: (courseId: number, materialId: number, payload: { modelConfigId: number; prompt?: string; force?: boolean }) =>
    request<VisionAnalysis>(`/courses/${courseId}/materials/${materialId}/vision`, { method: 'POST', body: JSON.stringify(payload) }),
}

export interface UploadProgress {
  loaded: number
  total: number
  percent: number
}

/** 教材上传：用 XHR 才能拿到上传进度（fetch 不提供 upload progress）。 */
export function uploadCourseMaterial(
  file: File,
  onProgress?: (progress: UploadProgress) => void,
): Promise<CourseDetail> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${apiBase}/courses/upload`)

    xhr.upload.onprogress = (event) => {
      if (!onProgress || !event.lengthComputable) return
      onProgress({
        loaded: event.loaded,
        total: event.total,
        percent: Math.max(1, Math.round((event.loaded / event.total) * 100)),
      })
    }

    xhr.onerror = () => reject(new ApiError('上传失败：无法连接后端服务'))
    xhr.onabort = () => reject(new ApiError('上传已取消'))
    xhr.onload = () => {
      let payload: { code?: number; message?: string; data?: CourseDetail } | null = null
      try {
        payload = JSON.parse(xhr.responseText)
      } catch {
        payload = null
      }
      if (xhr.status >= 200 && xhr.status < 300 && payload?.code === 0 && payload.data) {
        resolve(payload.data)
        return
      }
      reject(
        new ApiError(
          payload?.message ?? `上传失败（HTTP ${xhr.status}）`,
          payload?.code ?? xhr.status,
          xhr.status,
        ),
      )
    }

    const form = new FormData()
    form.append('file', file)
    // XHR 走的是原生 API，不会经过 request() 的头部拼装，必须手动带上会话的 CSRF 令牌，
    // 否则后端 require_csrf 会直接返回 403「CSRF 校验失败」（与文件本身无关）。
    xhr.withCredentials = true
    for (const [name, value] of Object.entries(getCsrfHeaders())) xhr.setRequestHeader(name, value)
    xhr.send(form)
  })
}

/** AI 学习教室（P1.3）：会话、上下文与停止生成。流式接口见 api/classroomStream.ts */
export const classroomApi = {
  teaching: (sessionId: number) => request<import('./types').TeachingState>(`/classroom/sessions/${sessionId}/teaching`),
  control: (sessionId: number, payload: { requestId: string; expectedRevision: number; action: import('./types').TeachingAction }) =>
    request<{ teaching: import('./types').TeachingState; nextKnowledgePointId: number | null; courseComplete: boolean }>(`/classroom/sessions/${sessionId}/teaching/control`, { method: 'POST', body: JSON.stringify(payload) }),
  context: (courseId: number, pointId: number) =>
    request<ClassroomContext>(`/classroom/context?courseId=${courseId}&pointId=${pointId}`),
  openSession: (payload: SessionOpenPayload) =>
    request<ClassroomSession>('/classroom/sessions', { method: 'POST', body: JSON.stringify(payload) }),
  session: (sessionId: number) => request<ClassroomSession>(`/classroom/sessions/${sessionId}`),
  stop: (sessionId: number) =>
    request<StopStreamResult>(`/classroom/sessions/${sessionId}/stop`, { method: 'POST' }),
}

function queryString(params: Record<string, string | number | undefined | null>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') search.set(key, String(value))
  }
  const query = search.toString()
  return query ? `?${query}` : ''
}

/** 学习档案、学习历史、错题与断点续学（P1.5） */
export const learningApi = {
  startActivity: (payload: { courseId: number; knowledgePointId: number; sessionId?: number }) =>
    request<LearningActivityState>('/learning/activities/start', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  heartbeat: (activityId: number, activeSecondsDelta: number) =>
    request<LearningActivityState>(`/learning/activities/${activityId}/heartbeat`, {
      method: 'POST',
      body: JSON.stringify({ activeSecondsDelta }),
    }),
  finishActivity: (
    activityId: number,
    payload: { result?: 'finished' | 'completed' | 'interrupted'; reason?: string } = {},
  ) =>
    request<LearningActivityState>(`/learning/activities/${activityId}/finish`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  resume: () => request<ResumeInfo | null>('/learning/resume'),
  breakpoint: (sessionId: number) =>
    request<BreakpointState>(`/learning/sessions/${sessionId}/breakpoint`),
  saveBreakpoint: (
    sessionId: number,
    payload: { clientSeq: number; draftAnswer: string; inputMode: 'ASK' | 'ANSWER' },
  ) =>
    request<BreakpointState>(`/learning/sessions/${sessionId}/breakpoint`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),

  overview: () => request<ArchiveOverview>('/learning/overview'),
  courses: () => request<CourseLearningProgress[]>('/learning/courses'),
  mastery: (params: { courseId?: number; chapterId?: number } = {}) =>
    request<MasteryOverview>(
      `/learning/mastery${queryString({ courseId: params.courseId, chapterId: params.chapterId })}`,
    ),
  history: (
    params: {
      courseId?: number
      pointId?: number
      from?: string
      to?: string
      limit?: number
      offset?: number
    } = {},
  ) => request<LearningHistoryPage>(`/learning/history${queryString(params)}`),
  historyDetail: (activityId: number) =>
    request<LearningHistoryDetail>(`/learning/history/${activityId}`),
  report: (courseId?: number) =>
    request<LearningReport>(`/learning/report${queryString({ courseId })}`),

  mistakes: (
    params: {
      courseId?: number
      pointId?: number
      errorType?: string
      status?: string
      limit?: number
      offset?: number
    } = {},
  ) => request<MistakePage>(`/learning/mistakes${queryString(params)}`),
  mistake: (mistakeId: number) => request<MistakeDetail>(`/learning/mistakes/${mistakeId}`),
  updateMistake: (mistakeId: number, status: 'open' | 'understood') =>
    request<MistakeRecord>(`/learning/mistakes/${mistakeId}`, {
      method: 'PATCH',
      body: JSON.stringify({ status }),
    }),
  practiceMistake: (mistakeId: number) =>
    request<{ courseId: number; knowledgePointId: number; sessionId: number; route: string }>(
      `/learning/mistakes/${mistakeId}/practice`,
      { method: 'POST' },
    ),
}


export const pdfPageApi = {
  review: (courseId: number) => request<PdfPageReview>(`/courses/${courseId}/pdf-pages`),
  save: (courseId: number, revision: number, pages: PdfPageChoice[]) =>
    request<PdfPageReview>(`/courses/${courseId}/pdf-pages`, { method: 'PUT', body: JSON.stringify({ revision, pages: pages.map(({ pageNumber, role, included }) => ({ pageNumber, role, included })) }) }),
  analyses: (courseId: number, pointId: number) => request<SourceVisionAnalysis[]>(`/courses/${courseId}/knowledge-points/${pointId}/source-vision`),
  analyze: (courseId: number, pointId: number, payload: { materialId: number; modelConfigId: number; prompt?: string; force?: boolean }) =>
    request<SourceVisionAnalysis>(`/courses/${courseId}/knowledge-points/${pointId}/source-vision`, { method: 'POST', body: JSON.stringify(payload) }),
}
