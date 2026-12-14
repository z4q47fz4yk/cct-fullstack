/**
 * 活动数据导入模板（xlsx）解析工具
 *
 * 新版模板（与活动数据列表字段对齐，单工作表「活动数据导入」）：
 *   *工序 | *资源名称 | *用量 | *使用日期 | 阶段 | 类别 | 单位 | 单价（元） | 碳排放因子 | 口径
 *
 * 旧版多工作表模板仍兼容：
 *   建材生产 | 建材运输 | 施工建造：分部工程 | *时间 | *名称 | 规格型号 | *单位 | *数量 [| 口径]
 *
 * 解析规则：
 * - 按表头名称定位列（忽略 * 必填标记与空白），不依赖固定列序；
 * - 工序（或旧版分部工程）→ 匹配施工工序名称/编码，未匹配由后端按名称自动创建；
 * - 资源名称（或旧版名称）→ 匹配项目资源库名称，未匹配由后端按名称自动创建；
 * - 使用日期（或旧版时间）：Excel 日期 / 序列号 / YYYY-MM-DD 文本，留空或无效则用页面当前日期或今天；
 * - 阶段、口径留空时按资源类别 / 页面当前口径处理；
 * - 导入不做行级业务校验（缺工序/资源/用量/日期或用量 <= 0 均不拦截）。
 */
import * as XLSX from 'xlsx'
import { usageStageOf } from '@/utils/usageStage'
import type { ResourceCategory } from '@/types/resource'

export type MonitorUsageType = 'PLANNED' | 'ACTUAL'
export type MonitorStage = 'production' | 'transport' | 'construction' | 'reduction'

export interface MonitorTemplateRow {
  /** 工序名称或编码（旧版为分部工程） */
  division: string
  /** 使用日期 YYYY-MM-DD（null = 用页面当前日期） */
  date: string | null
  /** 资源名称 */
  name: string
  /** 规格型号（旧版字段，仅辅助展示） */
  spec: string
  /** 单位 */
  unit: string
  /** 用量 */
  quantity: number
  /** 口径（null = 用页面当前口径） */
  usageType: MonitorUsageType | null
  /** 阶段（显式阶段列或工作表名推断；null = 按资源类别推断） */
  stage: MonitorStage | null
  /** 类别（可选，用于辅助核对） */
  category: string
  /** 单价 / 碳排放因子（可选，资源已存在时以资源库为准） */
  unitPrice: number | null
  carbonFactor: number | null
}

export interface MonitorParseResult {
  rows: MonitorTemplateRow[]
  /** 兼容保留字段：导入已取消行级校验，恒为空数组 */
  errors: string[]
}

/** 工作表名 → 阶段 */
const SHEET_STAGE: Record<string, MonitorStage> = {
  建材生产: 'production',
  建材运输: 'transport',
  施工建造: 'construction',
  建筑建造: 'construction',
  减碳措施: 'reduction',
}

/** 单元格 → 去空字符串（仅处理标量；其余类型视为空） */
function norm(v: unknown): string {
  if (typeof v === 'string') return v.trim()
  if (typeof v === 'number' || typeof v === 'boolean' || typeof v === 'bigint') {
    return String(v)
  }
  return ''
}

/** 表头单元格规范化：去掉 * 必填标记、空白与括号说明 */
function normalizeHeader(v: unknown): string {
  return norm(v)
    .replace(/^\*+/, '')
    .replace(/[（(].*$/, '')
    .replace(/\s+/g, '')
    .trim()
}

function fmtDate(d: Date): string {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

/** 时间列 → YYYY-MM-DD（支持 Date / Excel 序列号 / 文本） */
function toDateStr(v: unknown): string | null {
  if (v == null || v === '') return null
  if (v instanceof Date && !Number.isNaN(v.getTime())) return fmtDate(v)
  if (typeof v === 'number') {
    const parsed = XLSX.SSF.parse_date_code(v)
    if (parsed) return fmtDate(new Date(parsed.y, parsed.m - 1, parsed.d))
    return null
  }
  const m = norm(v).match(/(\d{4})[-/年.](\d{1,2})[-/月.](\d{1,2})/)
  if (m?.[1] && m[2] && m[3]) {
    return `${m[1]}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}`
  }
  return null
}

function parseUsageType(v: unknown): MonitorUsageType | null {
  const s = norm(v).toUpperCase()
  if (s.includes('实际') || s === 'ACTUAL') return 'ACTUAL'
  if (s.includes('计划') || s === 'PLANNED') return 'PLANNED'
  return null
}

function parseStage(v: unknown): MonitorStage | null {
  const s = norm(v)
  if (!s) return null
  if (s.includes('生产')) return 'production'
  if (s.includes('运输')) return 'transport'
  if (s.includes('建造') || s.includes('施工')) return 'construction'
  if (s.includes('减碳') || s.includes('减排')) return 'reduction'
  return SHEET_STAGE[s] ?? null
}

function parseNumber(v: unknown): number | null {
  if (v == null || norm(v) === '') return null
  const n = typeof v === 'number' ? v : Number(norm(v).replace(/,/g, ''))
  return Number.isFinite(n) ? n : null
}

/** 表头别名 → 内部字段键 */
const HEADER_ALIASES: Record<string, string> = {
  工序: 'division',
  分部工程: 'division',
  工序名称: 'division',
  资源名称: 'name',
  名称: 'name',
  材料名称: 'name',
  用量: 'quantity',
  数量: 'quantity',
  使用日期: 'date',
  时间: 'date',
  日期: 'date',
  阶段: 'stage',
  类别: 'category',
  资源类别: 'category',
  规格型号: 'spec',
  单位: 'unit',
  计量单位: 'unit',
  单价: 'unitPrice',
  碳排放因子: 'carbonFactor',
  因子系数: 'carbonFactor',
  口径: 'usageType',
  数据口径: 'usageType',
}

/** 必需列（任一表头组合需同时包含工序、名称、用量） */
const REQUIRED_KEYS = ['division', 'name', 'quantity']

interface HeaderMap {
  [key: string]: number
}

function mapHeaders(row: unknown[]): HeaderMap | null {
  const map: HeaderMap = {}
  row.forEach((cell, idx) => {
    const key = HEADER_ALIASES[normalizeHeader(cell)]
    if (key && map[key] === undefined) map[key] = idx
  })
  return REQUIRED_KEYS.every((k) => map[k] !== undefined) ? map : null
}

interface MonitorSheet {
  stage: MonitorStage | null
  grid: unknown[][]
}

function readSheets(data: ArrayBuffer): MonitorSheet[] {
  const wb = XLSX.read(data, { type: 'array' })
  return wb.SheetNames.map((name) => ({
    stage: SHEET_STAGE[norm(name)] ?? null,
    grid: XLSX.utils.sheet_to_json<unknown[]>(wb.Sheets[name]!, {
      header: 1,
      defval: null,
      raw: true,
    }),
  })).filter((s) => s.grid.length > 0)
}

/** 判断上传文件是否匹配活动数据导入模板（新版或旧版任一工作表表头命中即可） */
export function isMonitorMaterialTemplate(data: ArrayBuffer): boolean {
  try {
    return readSheets(data).some((s) => mapHeaders(s.grid[0] ?? []) !== null)
  } catch {
    return false
  }
}

/** 解析活动数据导入模板：表头驱动，兼容新旧模板 */
export function parseMonitorMaterialTemplate(data: ArrayBuffer): MonitorParseResult {
  const rows: MonitorTemplateRow[] = []
  const errors: string[] = []

  for (const sheet of readSheets(data)) {
    const headerMap = mapHeaders(sheet.grid[0] ?? [])
    if (!headerMap) continue
    const [, ...grid] = sheet.grid

    grid.forEach((cells) => {
      const cell = (key: string) => (headerMap[key] !== undefined ? cells[headerMap[key]] : null)
      const division = norm(cell('division'))
      const name = norm(cell('name'))
      const qtyRaw = cell('quantity')

      // 整行空白跳过（空行）
      if (!division && !name && (qtyRaw == null || qtyRaw === '')) return

      // 导入不做校验拦截：缺失项与非法数值/日期均保留并交由后续默认值/自动创建处理
      const quantity = parseNumber(qtyRaw) ?? 0
      const date = toDateStr(cell('date'))

      rows.push({
        division,
        date,
        name,
        spec: norm(cell('spec')),
        unit: norm(cell('unit')),
        quantity,
        usageType: parseUsageType(cell('usageType')),
        stage: parseStage(cell('stage')) ?? sheet.stage,
        category: norm(cell('category')),
        unitPrice: parseNumber(cell('unitPrice')),
        carbonFactor: parseNumber(cell('carbonFactor')),
      })
    })
  }

  return { rows, errors }
}

/** 根据资源类别与名称推断阶段（供导入时与模板阶段列比对） */
export function inferStageFromResource(name: string, category: ResourceCategory): MonitorStage {
  return usageStageOf(name, category)
}
