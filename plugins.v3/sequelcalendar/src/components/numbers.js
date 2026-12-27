const number = (name, min, max, unit, step = 1) => ({ name, min, max, unit, step })
export const fields = {
  future_days: number('未来定档', 1, 365, '天'),
  movie_past_days: number('电影回看', 14, 365, '天'),
  tv_past_days: number('剧集回看', 14, 365, '天'),
  per_library: number('每栏目名额', 1, 100, '部'),
  min_vote: number('续集最低评分', 0, 10, '分', 0.5),
  max_workers: number('并发请求', 1, 8, '个'),
}

export function validNumber(key, n) {
  const { min, max, step } = fields[key]
  return Number.isFinite(n) && n >= min && n <= max && (step < 1 || Number.isInteger(n))
}
