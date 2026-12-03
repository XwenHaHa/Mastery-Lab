import type { ModelConfig, ModelConfigCreatePayload } from '@/api/types'

type PortableModel = Pick<ModelConfig, 'name' | 'baseUrl' | 'modelName' | 'isDefault'>
export type ImportRow = PortableModel & { state: 'pending' | 'existing' | 'duplicate' | 'created'; key: string }
export const maxFileBytes = 1024 * 1024

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function textField(value: unknown, max: number): value is string {
  return typeof value === 'string' && value.trim().length > 0 && value.length <= max
}

function portableModel(value: unknown, index: number): PortableModel {
  const prefix = `第 ${index + 1} 项：`
  if (!isRecord(value) || Object.keys(value).some(key => !['name', 'baseUrl', 'modelName', 'isDefault'].includes(key))) {
    throw new Error(prefix + '包含不支持的字段，请使用不含密钥的配置文件。')
  }
  const { name, baseUrl, modelName, isDefault } = value
  if (!textField(name, 80) || !textField(modelName, 160) || !textField(baseUrl, 500) || typeof isDefault !== 'boolean') {
    throw new Error(prefix + '请检查配置名称、模型名称、接口地址及默认标记。')
  }
  const url = baseUrl.trim()
  let parsed: URL
  try { parsed = new URL(url) } catch { throw new Error(prefix + '接口地址无效。') }
  if (!/^https?:\/\//i.test(url) || /[\s\\]/.test(url)) {
    throw new Error(prefix + '接口地址必须是完整的 HTTP 或 HTTPS 地址。')
  }
  if (parsed.username || parsed.password || /[?#]/.test(url)) {
    throw new Error(prefix + '请先从接口地址移除账号、密码、查询参数或片段，以免携带凭据。')
  }
  return { name: name.trim(), baseUrl: url, modelName: modelName.trim(), isDefault }
}

function checkSize(text: string): void {
  if (new Blob([text]).size > maxFileBytes) throw new Error('配置文件不能超过 1 MiB。')
}

export function exportModels(items: PortableModel[]): string {
  if (!items.length) throw new Error('没有可导出的模型配置。')
  const models = items.map(({ name, baseUrl, modelName, isDefault }, index) => portableModel({ name, baseUrl, modelName, isDefault }, index))
  const text = JSON.stringify({ version: 1, models }, null, 2)
  checkSize(text)
  return text
}

export function readModels(text: string): PortableModel[] {
  checkSize(text)
  let file: unknown
  try { file = JSON.parse(text.replace(/^\uFEFF/, '')) } catch { throw new Error('无法解析 JSON，请选择模型配置导出的文件。') }
  if (!isRecord(file) || file.version !== 1 || Object.keys(file).some(key => key !== 'version' && key !== 'models')) {
    throw new Error('不支持的模型配置格式或版本，请使用版本 1 的导出文件。')
  }
  if (!Array.isArray(file.models) || !file.models.length) throw new Error('文件中没有可导入的模型配置。')
  return file.models.map(portableModel)
}

export function previewModels(models: PortableModel[], existing: Pick<PortableModel, 'name'>[]): ImportRow[] {
  const existingNames = new Set(existing.map(row => row.name))
  const seen = new Set<string>()
  return models.map(row => {
    const state = existingNames.has(row.name) ? 'existing' : seen.has(row.name) ? 'duplicate' : 'pending'
    seen.add(row.name)
    return { ...row, state, key: '' }
  })
}

export function pendingModels(rows: ImportRow[], emptyTarget: boolean): ImportRow[] {
  const pending = rows.filter(row => row.state === 'pending')
  return emptyTarget ? pending.sort((left, right) => Number(right.isDefault) - Number(left.isDefault)) : pending
}

export function createPayload({ name, baseUrl, modelName, key }: ImportRow): ModelConfigCreatePayload {
  return { name, baseUrl, modelName, apiKey: key.trim(), isDefault: false }
}
