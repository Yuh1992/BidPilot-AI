import { categoryNames, labels, type Review, type Risk, type Outcome } from './reviews'

const palette = { high:'#dc5146', medium:'#ed9e2f', low:'#4481db' }

export function riskRing(counts: Review['risk_counts']) {
  const levels = (Object.keys(palette) as Risk[]).map(key => ({
    key, color: palette[key], count: counts[key],
  }))
  const total = levels.reduce((sum, level) => sum + level.count, 0)
  let end = 0
  const stops = levels.filter(level => level.count).map(level => {
    const start = end
    end += level.count / total * 100
    return level.color + ' ' + start + '% ' + end + '%'
  })
  return { levels, total, fill: total ? 'conic-gradient(' + stops.join(',') + ')' : '#e8eef6' }
}

export function categoryRows(task: Pick<Review, 'category_counts' | 'categories'>) {
  const keys = Object.keys(labels) as Outcome[]
  const rows = Object.keys(categoryNames).map(key => {
    const counts = task.category_counts[key]!
    const total = keys.reduce((sum, k) => sum + counts[k], 0)
    const state = task.categories.includes(key) ? '未单列' : '未选择'
    const detail = keys.map(k => labels[k] + ' ' + counts[k]).join('，')
    const description = categoryNames[key] + ' · ' + (total ? total + ' 项，' + detail : state)
    return { key, total, counts, state, description }
  })
  const max = Math.max(1, ...rows.map(row => row.total))
  return rows.map(row => ({
    ...row,
    widths: Object.fromEntries(keys.map(k => [k, 100 * row.counts[k] / max])),
  }))
}
