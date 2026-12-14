import type { TaskResp } from '@/client/types.gen'

/**
 * 计算工序的起始天数（支持 FS/SS/FF 与有符号 lag）
 *
 * lag 语义与后端 CPM / NSGA-II 保持一致：
 * - FS: 前置结束 + lag
 * - SS: 前置开始 + lag
 * - FF: 前置结束 + lag - 本工序工期
 * 负 lag 允许提前/重叠；结果小于 0 时截断到 0。
 * 带验收窗口的工序（windowDays）在依赖推导后取整到首个窗口日。
 */
export function calculateStartDay(task: TaskResp, taskMap: Map<number, TaskResp>): number {
  if (!task.predecessors || task.predecessors.length === 0) {
    return snapToWindow(0, task.windowDays)
  }

  let maxStartDay = 0
  for (const pred of task.predecessors) {
    const predTask = taskMap.get(pred.id)
    if (predTask) {
      const predStartDay = calculateStartDay(predTask, taskMap)
      const predEndDay = predStartDay + predTask.duration
      const lag = pred.lag ?? 0
      let candidate: number
      if (pred.type === 'SS') {
        candidate = predStartDay + lag
      } else if (pred.type === 'FF') {
        candidate = predEndDay + lag - task.duration
      } else {
        candidate = predEndDay + lag
      }
      maxStartDay = Math.max(maxStartDay, candidate)
    }
  }
  return snapToWindow(Math.max(0, maxStartDay), task.windowDays)
}

/** 把开始日取整到首个不早于它的验收窗口；无窗口时原样返回。 */
export function snapToWindow(startDay: number, windowDays?: number[] | null): number {
  if (!windowDays || windowDays.length === 0) return startDay
  const hit = windowDays.find((day) => day >= startDay)
  return hit ?? startDay
}

/**
 * 计算工序的“控制性前置工序”：决定其开始日的那条依赖。
 *
 * 多个前置同时成立时取候选开始日最大者；并列时取 id 较小者，
 * 保证排序结果确定。
 */
function controllingPredecessorId(
  task: TaskResp,
  taskMap: Map<number, TaskResp>,
  startDayMap: Map<number, number>,
): number | null {
  let best: { id: number; candidate: number } | null = null
  for (const pred of task.predecessors ?? []) {
    const predTask = taskMap.get(pred.id)
    if (!predTask) continue
    const predStartDay = startDayMap.get(pred.id) ?? 0
    const predEndDay = predStartDay + predTask.duration
    const lag = pred.lag ?? 0
    const candidate =
      pred.type === 'SS'
        ? predStartDay + lag
        : pred.type === 'FF'
          ? predEndDay + lag - task.duration
          : predEndDay + lag
    if (
      !best ||
      candidate > best.candidate ||
      (candidate === best.candidate && pred.id < best.id)
    ) {
      best = { id: pred.id, candidate }
    }
  }
  return best?.id ?? null
}

/**
 * 按依赖关系排序工序，用于甘特图从上到下的显示顺序
 *
 * 算法：
 * 1. 每条工序挂到它的控制性前置工序下，形成森林；
 * 2. 森林按先序遍历，同一前置下的分支按开始时间排序——先走完一个树枝，
 *    再走下一个树枝；
 * 3. 以先序优先级做 Kahn 拓扑排序，保证前置工序始终排在后继之上。
 *
 * 保证：
 * - 前置工序总在后继工序之上（菱形依赖也成立）；
 * - 同一控制性前置下的分支按开始时间升序、整枝连续；
 * - 结果确定，不依赖输入顺序。
 */
export function sortTasksForGantt<T extends TaskResp>(tasks: T[]): T[] {
  if (tasks.length === 0) return []

  const taskMap = new Map<number, T>()
  for (const t of tasks) taskMap.set(t.id, t)

  const startDayMap = new Map<number, number>()
  for (const t of tasks) startDayMap.set(t.id, calculateStartDay(t, taskMap))

  const byStart = (a: number, b: number) => {
    const sa = startDayMap.get(a) ?? 0
    const sb = startDayMap.get(b) ?? 0
    return sa !== sb ? sa - sb : a - b
  }

  // 1. 控制性前置关系构成的森林
  const children = new Map<number, number[]>()
  const parentOf = new Map<number, number | null>()
  for (const t of tasks) {
    parentOf.set(t.id, controllingPredecessorId(t, taskMap, startDayMap))
    children.set(t.id, [])
  }
  for (const t of tasks) {
    const parent = parentOf.get(t.id)
    if (parent != null) children.get(parent)?.push(t.id)
  }

  // 2. 先序遍历森林：同一前置下按开始时间升序，整枝走完再走下一枝
  const priority = new Map<number, number>()
  const visited = new Set<number>()
  let nextPriority = 0
  const visit = (id: number) => {
    if (visited.has(id)) return
    visited.add(id)
    priority.set(id, nextPriority++)
    const kids = children.get(id) ?? []
    kids.sort(byStart)
    for (const kid of kids) visit(kid)
  }

  const roots = tasks.filter((t) => parentOf.get(t.id) == null).map((t) => t.id)
  roots.sort(byStart)
  for (const id of roots) visit(id)

  // 依赖成环或前置缺失时，未访问节点按开始时间兜底
  const leftovers = tasks.filter((t) => !visited.has(t.id)).map((t) => t.id)
  leftovers.sort(byStart)
  for (const id of leftovers) visit(id)

  // 3. 按先序优先级做 Kahn 拓扑排序
  const successors = new Map<number, number[]>()
  const indegree = new Map<number, number>()
  for (const t of tasks) {
    successors.set(t.id, [])
    indegree.set(t.id, 0)
  }
  for (const t of tasks) {
    for (const pred of t.predecessors ?? []) {
      if (!taskMap.has(pred.id)) continue
      successors.get(pred.id)?.push(t.id)
      indegree.set(t.id, (indegree.get(t.id) ?? 0) + 1)
    }
  }

  const ready = tasks.filter((t) => (indegree.get(t.id) ?? 0) === 0).map((t) => t.id)
  const result: T[] = []
  const done = new Set<number>()
  while (ready.length > 0) {
    ready.sort((a, b) => (priority.get(a) ?? 0) - (priority.get(b) ?? 0))
    const id = ready.shift()!
    done.add(id)
    result.push(taskMap.get(id)!)
    for (const succ of successors.get(id) ?? []) {
      const left = (indegree.get(succ) ?? 0) - 1
      indegree.set(succ, left)
      if (left === 0) ready.push(succ)
    }
  }

  // 依赖成环时兜底：按先序优先级补齐，避免丢工序
  if (result.length < tasks.length) {
    const rest = tasks.filter((t) => !done.has(t.id)).map((t) => t.id)
    rest.sort((a, b) => (priority.get(a) ?? 0) - (priority.get(b) ?? 0))
    for (const id of rest) result.push(taskMap.get(id)!)
  }

  return result
}

