// Match SQLite LIKE's ASCII folding and wildcard semantics without compiling user input as a regex.
const fold = s => (s || '').replace(/[A-Z]/g, c => c.toLowerCase())
function matcher(search) {
  const needle = fold(search.trim())
  if (!needle) return null
  const pat = Array.from('%' + needle + '%')
  function like(s) {
    if (!/[%_]/.test(needle)) return fold(s).includes(needle)
    const chars = Array.from(fold(s))
    let i = 0, j = 0, star = -1, retry = 0
    while (i < chars.length) {
      if (pat[j] === '%') { star = j++; retry = i }
      else if (pat[j] === '_' || pat[j] === chars[i]) { ++i; ++j }
      else if (star >= 0) { j = star + 1; i = ++retry }
      else return false
    }
    while (pat[j] === '%') ++j
    return j === pat.length
  }
  return item => like(item.title) || like(item.original_title) || like(item.source_titles) || like(item.collection_name)
}

export function savedSize(value) {
  return ['0', '50', '100'].includes(value) ? Number(value) : 50
}

const rank = { upcoming: 0, released: 1, tbd: 2 }
const cmp = (a, b) => a < b ? -1 : a > b ? 1 : 0
function byTitle(a, b) {
  // UTF-8 BINARY collation compares Unicode code points, including supplementary characters.
  for (let i = 0; i < a.length && i < b.length; i++) {
    const diff = a.codePointAt(i) - b.codePointAt(i)
    if (diff) return diff
  }
  return a.length - b.length
}
function comparator(tab, sort) {
  return (a, b) => {
    const date = cmp(a.release_date, b.release_date)
    const vote = b.vote_average - a.vote_average
    const sub = a.is_subscribed - b.is_subscribed
    let result
    if (sort === 'date_desc' || sort === 'date_asc') {
      result = Number(!a.release_date) - Number(!b.release_date) || (sort === 'date_desc' ? -date : date) || vote
    } else if (sort === 'vote_desc') result = vote || -date
    else if (tab === 'premiere') result = cmp(a.release_date.slice(0, 7), b.release_date.slice(0, 7)) ||
      (b.popularity || 0) - (a.popularity || 0) || date
    else if (tab === 'released') result = sub || -date || vote
    else if (tab === 'tbd') result = sub || vote || cmp(b.updated_at, a.updated_at)
    else result = rank[a.bucket] - rank[b.bucket] ||
      (a.bucket === 'upcoming' ? date : a.bucket === 'released' ? -date : 0) || vote
    return result || byTitle(a.title, b.title)
  }
}

export function selectItems(rows, tab, type, library, search, sort, opts = {}) {
  const matches = matcher(search)
  const tabs = { total: 0, upcoming: 0, released: 0, tbd: 0, subscribed: 0, ignored: 0, premiere: 0 }
  const types = { all: 0, movie: 0, tv: 0 }
  const libraries = Object.create(null)
  const list = []
  const day = opts.today
  const boundary = offset => new Date(Date.parse(day) + offset * 86400000).toISOString().slice(0, 10)
  const earliest = day && boundary(-14), latest = day && boundary(opts.future_days || 90)
  for (const row of rows) {
    if (matches && !matches(row)) continue
    const fresh = row.origin === 'premiere'
    const ignored = row.is_ignored || row.family_muted
    let bucket = row.bucket
    if (day) {
      const d = row.release_date
      const dated = d?.length === 10 && Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0, 10) === d
      if (!row.poster_path?.trim() || (!dated && (!opts.show_undated || fresh))) continue
      if (fresh && (d < earliest || d > latest)) continue
      if (dated && d <= day && ((row.vote_average || 0) < opts.minRating || (row.vote_count || 0) < opts.minVotes)) continue
      bucket = !dated ? 'tbd' : d > day ? 'upcoming' : 'released'
    }
    const status = fresh ? 'premiere' : bucket === 'tbd' && opts.show_undated ? 'upcoming' : bucket
    const relationOK = !opts.relation || opts.relation === 'all' || (row.origin || 'sequel') === opts.relation
    const eligible = fresh || relationOK
    const media = type === 'all' || type === row.media_type
    const lib = library === 'all' || library === row.source_library
    const category = tab === 'ignored' ? ignored :
      !ignored && (tab === 'calendar' || (eligible && tab === status) || (tab === 'subscribed' && row.is_subscribed))
    // Each facet ignores exactly its own selection. Status filters apply only to the two relation tabs.
    if (media && lib) {
      if (ignored) tabs.ignored++
      else {
        tabs.total++
        if (eligible) tabs[status]++
        if (row.is_subscribed) tabs.subscribed++
      }
    }
    if (!category) continue
    if (lib) { types.all++; types[row.media_type]++ }
    if (media && row.source_library) libraries[row.source_library] = (libraries[row.source_library] || 0) + 1
    if (media && lib) list.push(bucket === row.bucket ? row : { ...row, bucket })
  }
  return { tabs, types, libraries, list: list.sort(comparator(tab, sort)) }
}

export function posterUrl(item, small = false) {
  const path = item.poster_path
  if (!path) return ''
  const url = /^https?:\/\//.test(path) ? path :
    'https://image.tmdb.org/t/p/' + (small ? 'w185' : 'w342') + '/' + path.replace(/^\/+/, '')
  return '/api/v1/system/img/1?imgurl=' + encodeURIComponent(url) + '&cache=true'
}

export function displayTitle(item) {
  if (!item) return ''
  if (item.media_type === 'tv' && Number(item.season_number) > 0) {
    return `${item.title} · 第${item.season_number}季`
  }
  return item.title
}

export function cleanSourceShort(item) {
  const src = String(item.source_titles || '').replace(/^库内/, '').trim()
  if (src) return src
  return item.source_library || ''
}

export function cardSubLine(item) {
  const rdate = String(item.release_date || '').trim()
  const src = cleanSourceShort(item)
  if (!rdate) {
    // 待定档卡片左上角已经标了“待定档/已续订”，底部直接显示库内来源，避免重复
    return src || item.source_library || '待定档'
  }
  if (item.origin === 'related') return `${rdate} · ${src}`
  if (item.source_library) {
    return `${rdate} · ${item.source_library}`
  }
  return rdate
}

export function cardSubTooltip(item) {
  const parts = []
  if (item.release_date) parts.push(`日期: ${item.release_date}`)
  if (item.source_library) parts.push(`栏目: ${item.source_library}`)
  if (item.source_titles) parts.push(item.source_titles)
  return parts.join(' | ')
}

export function badgeInfo(item, day) {
  const rdate = String(item.release_date || '').trim()
  const isTv = item.media_type === 'tv'
  const verb = isTv ? '开播' : '上映'
  if (rdate.length >= 10) {
    const dt = new Date(rdate.slice(0, 10) + 'T00:00:00')
    if (!Number.isNaN(dt.getTime())) {
      const today = day ?? new Date().setHours(0, 0, 0, 0)
      const diff = Math.round((dt.getTime() - today) / 86400000)
      if (diff === 0) return { text: `今日${verb}`, tone: 'hot' }
      if (diff > 0 && diff <= 30) return { text: `${diff}天后${verb}`, tone: 'soon' }
      if (diff > 30) return { text: rdate.slice(0, 7), tone: 'future' }
      const ago = -diff
      if (ago <= 30) return { text: `${ago}天前${verb}`, tone: 'past' }
      return { text: `已${verb} ${rdate.slice(0, 4)}`, tone: 'past' }
    }
  }
  return { text: isTv ? '已续订' : '待定档', tone: 'tbd' }
}
