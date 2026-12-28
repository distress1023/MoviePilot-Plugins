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
  return item => like(item.title) || like(item.original_title) || like(item.source_titles) || like(item.collection_name) || like(item.family_name)
}

const rank = { upcoming: 0, released: 1, tbd: 2 }
const cmp = (a, b) => a < b ? -1 : a > b ? 1 : 0
function byTitle(a, b) {
  for (let i = 0; i < a.length && i < b.length; i++) {
    const diff = a.codePointAt(i) - b.codePointAt(i)
    if (diff) return diff
  }
  return a.length - b.length
}

// The release wall stays exhaustive. Only the order and the explanatory subline change.
export function completionRank(item, today) {
  const count = Math.max(0, Number(item.vote_count) || 0)
  const confidence = count / (count + 100)
  const rating = (Number(item.vote_average) || 0) * confidence + 6 * (1 - confidence)
  const shelf = item.origin === 'sequel' && item.shelf
  const last = shelf && shelf.last === item.item_key && shelf.held > 0
  const available = item.digital_date && item.digital_date <= today
  const newestSeason = last && item.media_type === 'tv' && item.season_number === shelf.total
  return (last ? 120 : 0) + (newestSeason ? 12 : 0) + (shelf ? 22 * shelf.held / shelf.total : 0) +
    (item.origin === 'sequel' ? 15 : 0) + (available ? 10 : 0) +
    rating * 4 + Math.min(10, Math.log10(count + 1) * 2)
}

export function completionNote(item) {
  const shelf = item.shelf
  if (!shelf || item.origin !== 'sequel') return cardSubLine(item)
  const unit = item.media_type === 'tv' ? '季' : '部'
  const text = shelf.last === item.item_key ? '仅缺这' + unit : '还缺 ' + (shelf.total - shelf.held) + ' ' + unit
  return text + '  ·  已入库 ' + shelf.held + '/' + shelf.total
}

export const UNMATCHED_LIBRARY = '未匹配栏目'

export function isOwnedRow(row) {
  return Boolean(row && (row.is_owned ?? row.owned))
}

export function subscriptionProgressText(progress, item = {}) {
  const p = progress || item.progress || {}
  const unmatched = item.match_status === 'unmatched'
  const status = p.status || 'unverified'
  const mediaType = p.media_type || item.media_type || ''
  const owned = Number(p.owned_count || 0)
  const total = Number(p.total_episodes || 0)
  let text
  if (status !== 'ok') text = '进度待核实'
  else if (mediaType === 'movie') text = owned > 0 ? '已入库' : '未入库'
  else if (!p.total_known) text = `已入库 ${owned} 集 · 总集数待定`
  else if (p.complete) text = `已收齐 ${total}/${total} 集`
  else text = `已入库 ${owned}/${total} 集`
  return unmatched ? `待匹配 · ${text}` : text
}

function episodeRangeText(numbers = []) {
  const values = [...new Set(numbers.map(Number).filter(Number.isFinite).sort((a, b) => a - b))]
  if (!values.length) return ''
  const parts = []
  let start = values[0], prev = values[0]
  for (const value of values.slice(1)) {
    if (value === prev + 1) { prev = value; continue }
    parts.push(start === prev ? String(start) : `${start}-${prev}`)
    start = prev = value
  }
  parts.push(start === prev ? String(start) : `${start}-${prev}`)
  return `第 ${parts.join('、')} 集`
}

export function subscriptionProgressDetail(progress, item = {}) {
  const p = progress || item.progress || {}
  const unmatched = item.match_status === 'unmatched'
  const status = p.status || 'unverified'
  const mediaType = p.media_type || item.media_type || ''
  const owned = Number(p.owned_count || 0)
  const total = Number(p.total_episodes || 0)
  let text
  if (status !== 'ok') text = '入库进度待核实'
  else if (mediaType === 'movie') text = owned > 0 ? '已入库' : '未入库'
  else if (!p.total_known) text = `已入库 ${owned} 集 · 总集数待定`
  else if (p.complete) text = `已收齐 ${total}/${total} 集`
  else {
    text = `已入库 ${owned}/${total} 集`
    if (p.conflict || p.out_of_range || p.unreliable_range) text += ' · 暂不判定收齐'
    else if (Number(p.missing_count) > 0) {
      text += ` · 还缺 ${Number(p.missing_count)} 集`
      if (Array.isArray(p.missing_episodes) && p.missing_episodes.length) {
        text += `（${episodeRangeText(p.missing_episodes)}）`
      }
    } else if (Number(p.missing_count) === 0) text += ' · 暂不判定收齐'
  }
  return unmatched ? `待匹配 · ${text}` : text
}

export function releaseWeeks(items, today) {
  const dayMs = 86400000
  const first = Date.parse(today) + dayMs
  const weeks = new Map()
  for (const item of items) {
    if (isOwnedRow(item) || item.subscription_only) continue
    const offset = (Date.parse(item.release_date) - first) / dayMs
    if (!Number.isInteger(offset) || offset < 0) continue
    const start = first + Math.floor(offset / 7) * 7 * dayMs
    if (!weeks.has(start)) {
      weeks.set(start, Array.from({ length: 7 }, (_, n) => {
        const date = new Date(start + n * dayMs)
        return { date: date.toISOString().slice(0, 10), weekday: '日一二三四五六'[date.getUTCDay()], titles: [] }
      }))
    }
    weeks.get(start)[offset % 7].titles.push(displayTitle(item))
  }
  return Array.from(weeks.keys()).sort((a, b) => a - b).map(k => weeks.get(k))
}

// The same film may be both recent and unrated. "All" counts each item once.
export function releaseDay(item, today) {
  const d = item.digital_date
  return item.media_type === 'movie' && d?.length === 10 && d > item.release_date && d <= today
    ? d : item.release_date
}

function benchKey(row) {
  const library = row.source_library || '_all'
  return row.vote_count === 0 ? library + ':unrated' : library
}

function comparator(tab, sort, premiereScope = 'all', today = '') {
  return (a, b) => {
    const date = cmp(a.release_date, b.release_date)
    const vote = b.vote_average - a.vote_average
    const sub = a.is_subscribed - b.is_subscribed
    const online = tab === 'premiere' && (premiereScope === 'recent' || premiereScope === 'all')
      ? cmp(releaseDay(b, today), releaseDay(a, today)) : -date
    let result
    if (tab === 'released' && sort === 'complete') {
      result = sub || completionRank(b, today) - completionRank(a, today) || -date || vote
    } else if (sort === 'date_desc' || sort === 'date_asc') {
      result = Number(!a.release_date) - Number(!b.release_date) || (sort === 'date_desc' ? -date : date) || vote
    } else if (sort === 'vote_desc') {
      result = vote || -date
    } else if (tab === 'premiere') {
      if (premiereScope === 'unrated') {
        result = (b.popularity || 0) - (a.popularity || 0) || -date
      } else if (premiereScope === 'acclaimed') {
        result = vote || (b.vote_count || 0) - (a.vote_count || 0) || -date
      } else if (premiereScope === 'recent') {
        result = online || (b.popularity || 0) - (a.popularity || 0) || vote
      } else if (premiereScope === 'upcoming') {
        result = cmp(a.release_date.slice(0, 7), b.release_date.slice(0, 7)) || (b.popularity || 0) - (a.popularity || 0) || date
      } else {
        // Upcoming months ascending first, then recent backfill descending by release date
        result = rank[a.bucket] - rank[b.bucket] ||
          (a.bucket === 'upcoming'
            ? (cmp(a.release_date.slice(0, 7), b.release_date.slice(0, 7)) || (b.popularity || 0) - (a.popularity || 0) || date)
            : (online || (b.popularity || 0) - (a.popularity || 0)))
      }
    } else if (tab === 'released') {
      result = sub || -date || vote
    } else if (tab === 'tbd') {
      result = sub || vote || cmp(b.updated_at, a.updated_at)
    } else {
      result = rank[a.bucket] - rank[b.bucket] ||
        (a.bucket === 'upcoming' ? date : a.bucket === 'released' ? -date : 0) || vote
    }
    return result || byTitle(a.title, b.title)
  }
}

export function selectItems(rows, tab, type, library, search, sort, opts = {}) {
  const matches = matcher(search)
  const tabs = { total: 0, upcoming: 0, released: 0, tbd: 0, subscribed: 0, ignored: 0, premiere: 0 }
  const types = { all: 0, movie: 0, tv: 0 }
  const libraries = Object.create(null)
  const premiereScopes = { all: 0, upcoming: 0, recent: 0, unrated: 0, acclaimed: 0 }
  const list = []
  const dismissed = Object.create(null)
  const day = opts.today
  const boundary = offset => new Date(Date.parse(day) + offset * 86400000).toISOString().slice(0, 10)
  // The backend verifies delayed theatrical releases against the selected window.
  const moviePast = 365
  const tvPast = Number(opts.tv_past_days || 90)
  const earliestMovie = day && boundary(-moviePast)
  const earliestTv = day && boundary(-tvPast)
  const latest = day && boundary(opts.future_days || 120)
  const recentStart = day && boundary(-29)
  const watchStart = day && boundary(-89)
  const pScope = opts.premiereScope || 'all'

  for (const row of rows) {
    if (matches && !matches(row)) continue
    const fresh = row.origin === 'premiere'
    const ignored = Boolean(row.is_ignored || row.family_muted)
    const owned = isOwnedRow(row)
    const subscribed = Boolean(row.is_subscribed)
    const subscriptionOnly = Boolean(row.subscription_only)
    const media = type === 'all' || type === row.media_type
    const rowLibrary = String(row.source_library || '').trim() || UNMATCHED_LIBRARY
    const lib = library === 'all' || library === rowLibrary

    // Subscription counts are independent of discovery filters, ignore/mute, and ownership.
    if (media && lib) {
      if (subscribed) tabs.subscribed++
      if (ignored) tabs.ignored++
    }

    const discoveryAllowed = !subscriptionOnly && row.discovery_visible !== 0 && row.discovery_visible !== false
    let bucket = row.bucket
    let discoveryPass = discoveryAllowed
    if (discoveryPass && day) {
      const d = row.release_date
      const dated = d?.length === 10 && Number.isFinite(Date.parse(d)) && new Date(d).toISOString().slice(0, 10) === d
      if (!row.poster_path?.trim() || (!dated && (!opts.show_undated || fresh))) discoveryPass = false
      else if (fresh) {
        const floor = row.media_type === 'movie' ? earliestMovie : earliestTv
        const online = releaseDay(row, day)
        if (d > latest || (d < floor && online < watchStart)) discoveryPass = false
        else if (row.vote_count === 0 && online < watchStart && !ignored && !subscribed) discoveryPass = false
      }
      if (discoveryPass) {
        if (dated && d <= day && ((row.vote_average || 0) < (opts.minRating || 0) || (row.vote_count || 0) < (opts.minVotes || 0))) {
          discoveryPass = false
        } else {
          bucket = !dated ? 'tbd' : d > day ? 'upcoming' : 'released'
        }
      }
    }
    const status = fresh ? 'premiere' : bucket === 'tbd' && opts.show_undated ? 'upcoming' : bucket
    const relationOK = !opts.relation || opts.relation === 'all' || (row.origin || 'sequel') === opts.relation
    const eligible = fresh || relationOK
    const released = fresh && bucket === 'released'
    const recent = released && (!day || releaseDay(row, day) >= recentStart)
    const unrated = released && row.vote_count === 0 && (!day || releaseDay(row, day) >= watchStart)
    const gate = opts.recent_gates?.[row.source_library]
    const acclaimed = released && row.vote_count >= Math.max(5, gate?.min_votes || 0)
      && row.vote_average >= Math.max(6, gate?.min_vote || 0)
    const scopeOK = tab !== 'premiere' || pScope === 'all' ||
      (pScope === 'upcoming' && bucket === 'upcoming') || (pScope === 'recent' && recent) ||
      (pScope === 'unrated' && unrated) || (pScope === 'acclaimed' && acclaimed)

    if (media && lib && discoveryPass) {
      if (ignored && released && scopeOK && opts.dismissed?.has(row.item_key)) {
        const key = benchKey(row)
        dismissed[key] = (dismissed[key] || 0) + 1
      }
      if (!ignored && !owned) {
        tabs.total++
        if (eligible) tabs[status]++
        if (fresh) {
          premiereScopes.all++
          if (bucket === 'upcoming') premiereScopes.upcoming++
          if (recent) premiereScopes.recent++
          if (unrated) premiereScopes.unrated++
          if (acclaimed) premiereScopes.acclaimed++
        }
      }
    }

    let category
    if (tab === 'subscribed') category = subscribed
    else if (tab === 'ignored') category = ignored
    else {
      category = Boolean(discoveryPass && !ignored && !owned && !subscriptionOnly && scopeOK &&
        (tab === 'calendar' || (eligible && tab === status)))
    }
    if (!category) continue
    if (lib) {
      types.all++
      if (row.media_type === 'movie' || row.media_type === 'tv') types[row.media_type]++
    }
    if (media) libraries[rowLibrary] = (libraries[rowLibrary] || 0) + 1
    if (media && lib) list.push(bucket === row.bucket ? row : { ...row, bucket })
  }
  return { tabs, types, libraries, premiereScopes, dismissed, list: list.sort(comparator(tab, sort, pScope, day)) }
}

/**
 * Apply over-fetch bench slicing to recent premiere backfill items:
 * Shows up to `limit` per library without immediately shifting in replacements when the user ignores cards in-session.
 */
export function slicePremiereBench(items, perLibrary = 40, extra = 0, dismissedInSession = {}) {
  const capPerLib = Math.max(1, Number(perLibrary || 20)) + Math.max(0, Number(extra || 0))
  const counts = Object.create(null)
  const visible = []
  let benchRemaining = 0
  for (const it of items) {
    if (isOwnedRow(it) || it.subscription_only) continue
    if (it.origin === 'premiere' && it.bucket === 'released') {
      const lib = benchKey(it)
      const dismissed = Math.max(0, Number(dismissedInSession[lib] || 0))
      const effectiveCap = Math.max(0, capPerLib - dismissed)
      const cur = counts[lib] || 0
      if (cur >= effectiveCap) {
        benchRemaining++
        continue
      }
      counts[lib] = cur + 1
    }
    visible.push(it)
  }
  return { visible, benchRemaining }
}

export function posterUrl(item, small = false) {
  const path = item.poster_path
  if (!path) return ''
  const url = /^https?:\/\//.test(path) ? path :
    'https://image.tmdb.org/t/p/' + (small === 'wide' ? 'w1280' : small ? 'w185' : 'w342') + '/' + path.replace(/^\/+/, '')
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

export function cardSubLine(item, today = '') {
  if (item.origin === 'premiere' && today && releaseDay(item, today) !== item.release_date) {
    return `数字版 ${item.digital_date} · ${item.source_library}`
  }
  const rdate = String(item.release_date || '').trim()
  const src = cleanSourceShort(item)
  if (!rdate) {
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
  if (item.digital_date) parts.push(`数字版: ${item.digital_date}`)
  if (item.source_library) parts.push(`栏目: ${item.source_library}`)
  if (item.source_titles) parts.push(item.source_titles)
  return parts.join(' | ')
}

export function badgeInfo(item, day) {
  const rdate = String(item.release_date || '').trim()
  const isTv = item.media_type === 'tv'
  const verb = isTv ? '开播' : '上映'
  const todayMs = day ?? new Date().setHours(0, 0, 0, 0)
  const todayIso = new Date(todayMs - new Date(todayMs).getTimezoneOffset() * 60000).toISOString().slice(0, 10)

  // Digital/physical release ready badge for released movies
  const ddate = String(item.digital_date || '').trim()
  if (!isTv && ddate.length === 10 && ddate <= todayIso && rdate && rdate <= todayIso) {
    return { text: '数字版', tone: 'digital', isSoon: false }
  }

  if (rdate.length >= 10) {
    const dt = new Date(rdate.slice(0, 10) + 'T00:00:00')
    if (!Number.isNaN(dt.getTime())) {
      const diff = Math.round((dt.getTime() - todayMs) / 86400000)
      if (diff === 0) return { text: `今日${verb}`, tone: 'hot', isSoon: true }
      if (diff > 0 && diff <= 7) return { text: `${diff} 天后`, tone: 'soon', isSoon: true }
      if (diff > 7 && diff <= 30) return { text: `${diff} 天后`, tone: 'soon', isSoon: false }
      if (diff > 30) return { text: rdate.slice(5, 10).replace('-', '/'), tone: 'future', isSoon: false }
      const ago = -diff
      if (ago <= 90) return { text: `已${verb} ${ago}天`, tone: 'past', isSoon: false }
      return { text: `已${verb} ${rdate.slice(0, 4)}`, tone: 'past', isSoon: false }
    }
  }
  return { text: isTv ? '已续订' : '待定档', tone: 'tbd', isSoon: false }
}
