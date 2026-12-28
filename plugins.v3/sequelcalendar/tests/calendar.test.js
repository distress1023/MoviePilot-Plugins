import { createSettingsSource, settingsDraft } from '../src/components/settingsSource.js'
import { fitWindow, windowSize, resizeWindow } from '../src/components/window.js'
import { validNumber } from '../src/components/numbers.js'
import test from 'node:test'
import assert from 'node:assert/strict'
import { releaseWeeks, completionNote, completionRank, selectItems, slicePremiereBench, posterUrl, badgeInfo,
  subscriptionProgressText, subscriptionProgressDetail, UNMATCHED_LIBRARY } from '../src/components/calendar.js'

const rows = [
  ['B', 'movie', '外语影片', 'released', 0, 0, '2025-01-01', 6],
  ['A', 'movie', '外语影片', 'released', 0, 1, '2025-04-01', 8],
  ['C', 'tv', '外语剧集', 'upcoming', 0, 0, '2029-01-01', 7],
  ['D', 'tv', '动画剧集', 'tbd', 0, 0, '', 9],
  ['E', 'tv', '外语剧集', 'tbd', 1, 0, '', 5],
].map(([title, media_type, source_library, bucket, is_ignored, is_subscribed, release_date, vote_average]) =>
  ({ title, media_type, source_library, bucket, is_ignored, is_subscribed, release_date, vote_average,
    original_title: 'Film ' + title, collection_name: title + '系列', source_titles: '已有《' + title + '》' }))
const select = (tab = 'calendar', type = 'all', library = 'all', search = '', sort = 'smart') =>
  selectItems(rows, tab, type, library, search, sort)
const order = (...args) => select(...args).list.map(r => r.title).join('')

test('counts ignore exactly one facet', () => {
  const r = select('upcoming', 'tv', '外语剧集')
  assert.deepEqual(r.tabs, { total: 1, premiere: 0, upcoming: 1, released: 0, tbd: 0, ignored: 1, subscribed: 0 })
  assert.deepEqual(r.types, { all: 1, movie: 0, tv: 1 })
  assert.equal(select('calendar', 'tv', '外语剧集').libraries['动画剧集'], 1)
  assert.equal(order('ignored'), 'E')
  assert.equal(order('subscribed'), 'A')
})
test('smart, date and vote sorting', () => {
  assert.equal(order(), 'CABD')
  assert.equal(order('released'), 'BA')
  assert.equal(order('calendar', 'all', 'all', '', 'date_desc'), 'CABD')
  assert.equal(order('calendar', 'all', 'all', '', 'date_asc'), 'BACD')
  assert.equal(order('calendar', 'all', 'all', '', 'vote_desc'), 'DACB')
})
test('SQLite-style case, wildcard and source search', () => {
  const search = term => order('calendar', 'all', 'all', term)
  assert.equal(search('film a'), 'A')
  assert.equal(search('《b》'), 'B')
  assert.equal(search('c系列'), 'C')
  assert.equal(search('F_l% D'), 'D')
  assert.equal(search('[.*]'), '')
  assert.equal(search('%'), 'CABD')
})
test('poster proxy, countdown, and digital release badge', () => {
  const it = { poster_path: '/test.jpg' }
  assert.match(posterUrl(it), /w342%2Ftest\.jpg&cache=true/)
  assert.match(posterUrl(it, true), /w185/)
  assert.equal(posterUrl({}), '')
  assert.equal(badgeInfo(rows[0], new Date(2025, 0, 1).getTime()).text, '今日上映')
  assert.equal(badgeInfo(rows[3]).text, '已续订')
  const dig = badgeInfo({ media_type: 'movie', release_date: '2026-10-01', digital_date: '2026-12-01', bucket: 'released' }, new Date(2026, 11, 27).getTime())
  assert.equal(dig.text, '数字版')
  assert.equal(dig.tone, 'digital')
})

const actual = rows.map(i => ({ ...i, origin: 'sequel', poster_path: '/p', vote_count: 8 }))
actual.push({ ...actual[2], origin: 'related', title: '衍生剧', vote_count: 0, vote_average: 0 })
actual.push({ ...actual[2], origin: 'premiere', title: '新番', vote_count: 0, vote_average: 0 })
actual.push({
  title: '近期高分电影', media_type: 'movie', source_library: '外语影片', bucket: 'released',
  is_ignored: 0, is_subscribed: 0, release_date: '2028-09-15', vote_average: 8.1, vote_count: 120,
  origin: 'premiere', poster_path: '/p2', original_title: 'Recent Hit', collection_name: '', source_titles: 'TMDB 新片定档',
})
actual.push({ ...actual[1], poster_path: ' ' }, { ...actual[1], release_date: '2028-02-31' })
const filter = (tab, opts = {}, type = 'all', lib = 'all') =>
  selectItems(actual, tab, type, lib, '', 'smart', { today: '2028-12-01', ...opts })

test('dual past-day windows (movie 120d / tv 90d), premiereScope switching, and future vote exemption', () => {
  assert.equal(filter('upcoming').list.length, 2)
  assert.equal(filter('upcoming', { show_undated: true }).list.length, 4)
  const score = { minRating: 9, minVotes: 5000 }
  assert.equal(filter('upcoming', score).list.length, 2)
  assert.equal(filter('released', score).list.length, 0)
  // Future zero-vote premiere survives minRating/minVotes while recent released premiere is filtered by score
  assert.equal(filter('premiere', score).list.length, 1)
  // Without score filter, premiere has 1 upcoming (新番) + 1 recent (近期高分电影 77 days ago < 120d)
  const pAll = filter('premiere')
  assert.equal(pAll.premiereScopes.upcoming, 1)
  assert.equal(pAll.premiereScopes.recent, 0)
  assert.equal(pAll.premiereScopes.acclaimed, 1)
  assert.equal(filter('premiere', { premiereScope: 'upcoming' }).list.map(x => x.title).join(','), '新番')
  assert.equal(filter('premiere', { premiereScope: 'acclaimed' }).list.map(x => x.title).join(','), '近期高分电影')
})

test('bench slicing prevents immediate backfill shift and isolates dismissals per library', () => {
  const pool = [
    ...Array.from({ length: 25 }, (_, i) => ({
      item_key: `movie:${i}`, origin: 'premiere', bucket: 'released', source_library: '外语影片',
    })),
    ...Array.from({ length: 22 }, (_, i) => ({
      item_key: `tv:${i}`, origin: 'premiere', bucket: 'released', source_library: '华语剧集',
    })),
  ]
  const s0 = slicePremiereBench(pool, 20, 0, {})
  assert.equal(s0.visible.length, 40)
  assert.equal(s0.benchRemaining, 7)
  // Dismissing 3 items in 外语影片 shrinks ONLY 外语影片 to 17 while 华语剧集 stays 20
  const afterDismiss = pool.filter(x => !['movie:0', 'movie:1', 'movie:2'].includes(x.item_key))
  const s1 = slicePremiereBench(afterDismiss, 20, 0, { 外语影片: 3 })
  assert.equal(s1.visible.filter(x => x.source_library === '外语影片').length, 17)
  assert.equal(s1.visible.filter(x => x.source_library === '华语剧集').length, 20)
  assert.equal(s1.benchRemaining, 7)
  // Dismissing all 20 items in 外语影片 leaves 0 visible for 外语影片 (does not pop in item #21)
  const afterAll20 = pool.filter(x => !(x.source_library === '外语影片' && Number(x.item_key.split(':')[1]) < 20))
  const s2 = slicePremiereBench(afterAll20, 20, 0, { 外语影片: 20 })
  assert.equal(s2.visible.filter(x => x.source_library === '外语影片').length, 0)
  assert.equal(s2.visible.filter(x => x.source_library === '华语剧集').length, 20)
  // Clicking "load more" reveals remaining bench
  const s3 = slicePremiereBench(afterDismiss, 20, 20, { 外语影片: 3 })
  assert.equal(s3.visible.length, 44)
  assert.equal(s3.benchRemaining, 0)
})

test('three facets agree under every relation, search and score combination', () => {
  for (const relation of ['all', 'sequel', 'related']) {
    for (const tab of ['upcoming', 'released', 'subscribed', 'ignored', 'premiere']) {
      for (const type of ['all', 'movie', 'tv']) {
        for (const lib of ['all', '外语影片', '外语剧集']) {
          for (const search of ['', '新', 'a']) {
            const opts = { today: '2028-12-01', relation, minRating: 7 }
            const run = (t, m, l) => selectItems(actual, t, m, l, search, 'smart', opts)
            const r = run(tab, type, lib)
            for (const key of ['upcoming', 'released', 'premiere', 'subscribed', 'ignored'])
              assert.equal(r.tabs[key], run(key, type, lib).list.length)
            for (const key of ['all', 'movie', 'tv']) assert.equal(r.types[key], run(tab, key, lib).list.length)
            for (const key of ['外语影片', '外语剧集']) assert.equal(r.libraries[key] || 0, run(tab, type, key).list.length)
          }
        }
      }
    }
  }
})

test('restoring dismissed items refunds the right slot even under title and family search', () => {
  const rows = ['A', 'B', 'C'].map((title, i) => ({
    title, family_name: '星际', origin: 'premiere', item_key: title, source_library: '动画电影',
    media_type: 'movie', bucket: 'released', is_ignored: !i, release_date: '2026-11-18', poster_path: '/p',
  }))
  const run = (search, scope = 'recent') => {
    const r = selectItems(rows, 'premiere', 'all', 'all', search, 'smart',
      { today: '2026-12-01', premiereScope: scope, dismissed: new Set(['A']) })
    const sliced = slicePremiereBench(r.list, 1, 0, r.dismissed)
    assert.equal(r.premiereScopes[scope], sliced.visible.length + sliced.benchRemaining)
    assert.equal(r.types.all, r.list.length)
    return sliced.visible.map(x => x.title)
  }
  assert.deepEqual(run('星际'), [])
  assert.deepEqual(run('B'), ['B'])
  rows[0].is_ignored = false
  assert.deepEqual(run('', 'all'), ['A'])
})

test('window edges preserve their opposite anchor and respect a shrinking viewport', () => {
  const start = { left: 125.5, top: 78, w: 900, h: 580 }
  for (const dir of ['n', 'w', 's', 'e', 'se']) {
    const r = resizeWindow({ ...start, dir }, 25, 16, 1440, 820)
    assert.equal(r.w, start.w + (dir.includes('e') ? 25 : dir === 'w' ? -25 : 0))
    assert.equal(r.h, start.h + (dir.includes('s') ? 16 : dir === 'n' ? -16 : 0))
    assert.equal(r.left, start.left + (dir === 'w' ? 25 : 0))
    assert.equal(r.top, start.top + (dir === 'n' ? 16 : 0))
  }
  for (const [w,h] of [[390,640],[770,480],[1280,720],[1440,820],[1536,864],[1920,960],[2560,1320]]) {
    const r = fitWindow({ ...start, left: 3000, top: -800 },w,h)
    assert.ok(r.left >= 0 && r.top >= 0 && r.left+r.w <= w && r.top+r.h <= h)
    assert.ok(windowSize({ w: Infinity, h: 600 },w,h).w === windowSize(null,w,h).w)
  }
  assert.equal(windowSize({ w: 1000, h: 460 },1440,820).h, 460)
})

test('blank, non-finite and fractional counts cannot be saved', () => {
  for (const n of ['', null, NaN, Infinity, 1.2, -1, 9]) assert.equal(validNumber('max_workers', n), false)
  assert.ok(validNumber('min_vote', 7.5))
  assert.ok(validNumber('movie_past_days', 14))
  assert.ok(!validNumber('tv_past_days', 13))
})

test('all premiere facets agree under scoring, muted families and bench overflow', () => {
  const pool = Array.from({length: 140}, (_, i) => ({
    item_key: String(i), title: 'A' + i, origin: 'premiere', release_date: i%4 ? '2026-12-01':'2027-01-02',
    poster_path: '/a', family_muted: i%7 === 0, is_ignored: i%13 === 0, vote_average: i%10, vote_count: i,
    media_type: i%2 ? 'tv':'movie', source_library: i%2 ? '华语剧集':'动画电影',
  }))
  for (const scope of ['upcoming','recent','unrated','acclaimed','all']) for (const minRating of [0,7.5]) {
    const r = selectItems(pool,'premiere','all','all','','smart',{today:'2026-12-27',minRating,premiereScope:scope})
    const s = slicePremiereBench(r.list, 8)
    assert.equal(r.premiereScopes[scope],s.visible.length+s.benchRemaining)
    assert.equal(r.tabs.premiere,r.premiereScopes.all)
    assert.equal(r.types.movie+r.types.tv,r.list.length)
    assert.equal(Object.values(r.libraries).reduce((a,b)=>a+b,0),r.list.length)
  }
})

test('release weeks preserve dates across years and skip empty intervals', () => {
  const weeks = releaseWeeks(['2027-01-20','2027-01-01','2026-12-31','2026-12-31','','2026-12-30']
    .map(release_date => ({ title: '片', release_date })), '2026-12-30')
  assert.equal(weeks.length, 2)
  assert.equal(weeks[0][0].titles.length, 2)
  assert.equal(weeks[0][1].weekday, '五')
  assert.equal(weeks[0][6].date, '2027-01-06')
  assert.equal(weeks[1][6].date, '2027-01-20')
})

test('completion puts the only missing release first without hiding or promoting subscribed rows', () => {
  const data = [1,2,3,4].map(n => ({ ...rows[0], item_key: 'movie:' + n, origin: 'sequel',
    vote_count: 100, vote_average: n + 5, is_subscribed: Number(n === 4),
    shelf: { held: 2, total: n === 2 || n === 4 ? 3 : 4, last: n === 2 || n === 4 ? 'movie:' + n : '' } }))
  const r = selectItems(data, 'released', 'all', 'all', '', 'complete')
  assert.deepEqual(r.list.map(x => x.item_key), ['movie:2','movie:3','movie:1','movie:4'])
  assert.equal(r.tabs.released, 4)
  assert.match(completionNote(data[1]), /仅缺这部/)
  assert.match(completionNote({ ...data[1], media_type: 'tv' }), /仅缺这季/)
  assert.equal(selectItems(data, 'released', 'all', 'all', '', 'vote_desc').list[0].item_key, 'movie:4')
})

test('digital availability and vote confidence count only when credible', () => {
  const rank = fields => completionRank({ vote_average: 8, ...fields }, '2026-12-30')
  assert.ok(rank({ vote_count: 1000 }) > rank({ vote_count: 1 }))
  assert.ok(rank({ digital_date: '2026-12-30' }) > rank({ digital_date: '2026-12-31' }))
  assert.ok(rank({ origin: 'sequel' }) > rank({ origin: 'related' }))
  assert.match(decodeURIComponent(posterUrl({poster_path:'/hero.jpg'}, 'wide')), /w1280\/hero.jpg/)
})

test('hover, click and repeated visits share a read within one window only', async () => {
  const paths = []
  const api = { get: async path => {
    paths.push(path)
    return { success: true, data: { config: { enabled: true }, available_libraries: ['外语影片'] } }
  } }
  const source = createSettingsSource(api)
  source.prime()
  const result = await Promise.all([source.read(), source.read()])
  assert.equal(result[0], result[1])
  await source.read()
  await Promise.all([source.libraries(), source.libraries()])
  assert.deepEqual(paths, ['plugin/SequelCalendar/config', 'plugin/SequelCalendar/libraries'])
  await createSettingsSource(api).read()
  assert.equal(paths.length, 3)
})

test('saved settings supersede a slow in-flight read', async () => {
  let release
  const source = createSettingsSource({ get: () => new Promise(resolve => { release = resolve }) })
  const slow = source.read()
  await Promise.resolve()
  source.saved({ enabled: false })
  release({ success: true, data: { config: { enabled: true } } })
  await slow
  assert.equal((await source.read()).config.enabled, false)
})

test('failed reads are retryable and do not cache default settings', async () => {
  let calls = 0
  const source = createSettingsSource({ get: async () => ++calls === 1
    ? { success: false } : { success: true, data: { config: { enabled: true } } } })
  await assert.rejects(source.read())
  assert.equal((await source.read()).config.enabled, true)
  assert.equal(calls, 2)
})

test('a discarded settings draft cannot mutate the host model or a later visit', () => {
  const defaults = { enabled: true, max_workers: 4, libraries: ['外语剧集'] }
  const saved = { enabled: false, libraries: ['动画电影'], unrelated: 'ignored' }
  const draft = settingsDraft(defaults, saved)
  draft.enabled = true
  draft.libraries.push('华语电影')
  assert.deepEqual(settingsDraft(defaults, saved), { enabled: false, max_workers: 4, libraries: ['动画电影'] })
  assert.deepEqual(defaults.libraries, ['外语剧集'])
})

test('premiere scopes overlap without double counting and use actual digital release days', () => {
  const rows = [
    ['Zero', '2027-03-01', 0, 0], ['Digital', '2026-11-30', 98, 7.5, '2027-03-02'],
    ['Old', '2027-01-01', 0, 0], ['Expired', '2026-12-03', 0, 0],
    ['Future', '2027-03-07', 0, 0], ['First vote', '2027-02-04', 1, 9],
    ['Early', '2027-02-05', 2, 7], ['Not yet digital', '2026-11-25', 44, 6.3, '2027-04-01'],
  ].map(([title, release_date, vote_count, vote_average, digital_date],i) => ({
    item_key: title, title, media_type:'movie', source_library:'外语影片', origin:'premiere',
    popularity:i+10, poster_path:'/p', release_date, vote_count, vote_average, digital_date,
  }))
  const run = scope => selectItems(rows, 'premiere', 'all', 'all', '', 'smart',
    {today:'2027-03-06', premiereScope:scope,recent_gates:{外语影片:{min_votes:40,min_vote:5.8}}})
  const by = scope => run(scope).list.map(r=>r.title)
  assert.deepEqual(by('recent'), ['Digital', 'Zero', 'Early'])
  assert.deepEqual(by('unrated'), ['Old','Zero'])
  assert.deepEqual(by('acclaimed'), ['Digital','Not yet digital'])
  assert.deepEqual(by('upcoming'), ['Future'])
  assert.equal(new Set(by('all')).size,7)
  for (const [scope, n] of Object.entries(run('all').premiereScopes)) {
    assert.equal(by(scope).length,n)
    assert.equal(run(scope).libraries['外语影片'], n)
  }
  rows[0].vote_count = 1
  assert.deepEqual(by('unrated'),['Old'])
  assert.ok(by('recent').includes('Zero'))
})

test('unrated and voted candidates do not take each other’s seats', () => {
  const pool = [0,0,18,19].map((vote_count,i)=>({item_key:i,source_library:'动画电影',
    bucket:'released',origin:'premiere',vote_count}))
  const result = slicePremiereBench(pool,1)
  assert.deepEqual(result.visible.map(i=>i.item_key),[0,2])
  assert.equal(result.benchRemaining,2)
})

const ownedRows = [
  { item_key: 'tv:95480:s6', title: '流人', media_type: 'tv', source_library: '外语剧集', origin: 'sequel',
    bucket: 'released', release_date: '2026-09-16', poster_path: '/p', vote_average: 8, vote_count: 100,
    is_subscribed: 1, is_owned: 1, is_ignored: 0 },
  { item_key: 'tv:95480:s7', title: '流人', media_type: 'tv', source_library: '外语剧集', origin: 'sequel',
    bucket: 'upcoming', release_date: '2027-10-01', poster_path: '/p', vote_average: 8, vote_count: 100,
    is_subscribed: 0, is_owned: 0, is_ignored: 0 },
  { item_key: 'movie:1457866', title: '已入库电影', media_type: 'movie', source_library: '外语影片', origin: 'sequel',
    bucket: 'released', release_date: '2026-11-24', poster_path: '/p', vote_average: 7, vote_count: 50,
    is_subscribed: 1, is_owned: 1, is_ignored: 0 },
  { item_key: 'tv:888:s1', title: '已入库衍生', media_type: 'tv', source_library: '外语剧集', origin: 'related',
    bucket: 'released', release_date: '2026-05-01', poster_path: '/p', vote_average: 7, vote_count: 50,
    is_subscribed: 1, is_owned: 1, is_ignored: 0 },
  { item_key: 'movie:700', title: '已入库新片', media_type: 'movie', source_library: '外语影片', origin: 'premiere',
    bucket: 'released', release_date: '2026-12-10', poster_path: '/p', vote_average: 8, vote_count: 100,
    is_subscribed: 1, is_owned: 1, is_ignored: 0 },
  { item_key: 'movie:702', title: '已入库待映新片', media_type: 'movie', source_library: '外语影片', origin: 'premiere',
    bucket: 'upcoming', release_date: '2027-02-02', poster_path: '/p', vote_average: 0, vote_count: 0,
    is_subscribed: 1, is_owned: 1, is_ignored: 0 },
  { item_key: 'movie:701', title: '未入库待映新片', media_type: 'movie', source_library: '外语影片', origin: 'premiere',
    bucket: 'upcoming', release_date: '2027-03-03', poster_path: '/p', vote_average: 0, vote_count: 0,
    is_subscribed: 0, is_owned: 0, is_ignored: 0 },
  { item_key: 'tv:555:s1', title: '未入库已订阅', media_type: 'tv', source_library: '外语剧集', origin: 'related',
    bucket: 'released', release_date: '2026-06-01', poster_path: '/p', vote_average: 7, vote_count: 50,
    is_subscribed: 1, is_owned: 0, is_ignored: 0 },
  { item_key: 'tv:556:s1', title: '未入库未订阅', media_type: 'tv', source_library: '外语剧集', origin: 'sequel',
    bucket: 'released', release_date: '2026-07-01', poster_path: '/p', vote_average: 7, vote_count: 50,
    is_subscribed: 0, is_owned: 0, is_ignored: 0 },
]
const runOwned = (source, tab, opts = {}, type = 'all', lib = 'all', search = '', sort = 'smart') =>
  selectItems(source, tab, type, lib, search, sort, { today: '2026-12-28', ...opts })
const keysOf = (source, tab, opts = {}, type = 'all', lib = 'all', search = '') =>
  runOwned(source, tab, opts, type, lib, search).list.map(r => r.item_key).sort()

test('owned subscribed rows live only in subscribed; unowned S07 stays on its own rules', () => {
  const subscribed = runOwned(ownedRows, 'subscribed')
  assert.deepEqual(subscribed.list.map(r => r.item_key).sort(),
    ['movie:1457866', 'movie:700', 'movie:702', 'tv:555:s1', 'tv:888:s1', 'tv:95480:s6'])
  assert.deepEqual(subscribed.tabs, { total: 4, upcoming: 1, released: 2, tbd: 0, subscribed: 6, ignored: 0, premiere: 1 })
  assert.deepEqual(keysOf(ownedRows, 'released'), ['tv:555:s1', 'tv:556:s1'])
  assert.deepEqual(keysOf(ownedRows, 'upcoming'), ['tv:95480:s7'])
  // S06 is owned+subscribed; S07 (same show, not owned) remains upcoming independently.
  assert.deepEqual(keysOf(ownedRows, 'subscribed', {}, 'all', 'all', '流人'), ['tv:95480:s6'])
  assert.deepEqual(keysOf(ownedRows, 'released', {}, 'all', 'all', '流人'), [])
  assert.deepEqual(keysOf(ownedRows, 'upcoming', {}, 'all', 'all', '流人'), ['tv:95480:s7'])
  // Owned+subscribed is absent from calendar and every discovery tab even with aliases.
  assert.deepEqual(keysOf(ownedRows, 'calendar'), ['movie:701', 'tv:555:s1', 'tv:556:s1', 'tv:95480:s7'])
  assert.deepEqual(keysOf(ownedRows.map(r => r.item_key === 'movie:700' ? { ...r, is_owned: undefined, owned: true } : r),
    'premiere'), ['movie:701'])
})

test('before/after S06 ownership changes pending facets by one but keeps subscribed count', () => {
  const before = ownedRows.map(r => r.item_key === 'tv:95480:s6' ? { ...r, is_owned: 0 } : r)
  const old = runOwned(before, 'released', {}, 'tv', '外语剧集')
  const now = runOwned(ownedRows, 'released', {}, 'tv', '外语剧集')
  assert.equal(old.list.length, 3)
  assert.equal(now.list.length, 2)
  assert.deepEqual(old.list.map(r => r.item_key).sort(), ['tv:555:s1', 'tv:556:s1', 'tv:95480:s6'])
  assert.deepEqual(now.list.map(r => r.item_key).sort(), ['tv:555:s1', 'tv:556:s1'])
  assert.equal(old.tabs.released - now.tabs.released, 1)
  assert.equal(old.types.tv - now.types.tv, 1)
  assert.equal(old.libraries['外语剧集'] - now.libraries['外语剧集'], 1)
  assert.equal(old.tabs.subscribed, now.tabs.subscribed)
  assert.equal(now.tabs.subscribed, 3)
  assert.equal(old.tabs.total - now.tabs.total, 1)
})

test('owned rows are excluded from premiere scopes, bench and release weeks', () => {
  const prem = runOwned(ownedRows, 'premiere')
  assert.deepEqual(prem.list.map(r => r.item_key), ['movie:701'])
  assert.deepEqual(prem.premiereScopes, { all: 1, upcoming: 1, recent: 0, unrated: 0, acclaimed: 0 })
  assert.equal(prem.tabs.premiere, 1)
  assert.deepEqual(keysOf(ownedRows, 'premiere', { premiereScope: 'recent' }), [])
  assert.deepEqual(keysOf(ownedRows, 'premiere', { premiereScope: 'acclaimed' }), [])
  assert.deepEqual(keysOf(ownedRows, 'premiere', { premiereScope: 'all' }), ['movie:701'])
  // Direct bench slicing never counts owned titles as visible or remaining bench.
  const bench = slicePremiereBench([
    { ...ownedRows[4], vote_count: 100 },
    { ...ownedRows[6] },
  ], 10)
  assert.deepEqual(bench.visible.map(r => r.item_key), ['movie:701'])
  assert.equal(bench.benchRemaining, 0)
  const weeks = releaseWeeks([
    { ...ownedRows[5], release_date: '2027-01-05', title: '已入库待映新片' },
    { ...ownedRows[6], release_date: '2027-01-06', title: '未入库待映新片' },
  ], '2026-12-28')
  assert.deepEqual(weeks.flatMap(w => w.flatMap(d => d.titles)), ['未入库待映新片'])
})

test('owned rows without subscription disappear, ignore and mute still win', () => {
  const noSub = ownedRows.map(r => r.item_key === 'tv:95480:s6' ? { ...r, is_subscribed: 0 } : r)
  assert.ok(!keysOf(noSub, 'subscribed').includes('tv:95480:s6'))
  assert.ok(!keysOf(noSub, 'released').includes('tv:95480:s6'))
  assert.ok(!keysOf(noSub, 'calendar').includes('tv:95480:s6'))
  assert.equal(runOwned(noSub, 'released').tabs.subscribed, 5)
  const ignored = ownedRows.map(r => r.item_key === 'tv:95480:s6' ? { ...r, is_ignored: 1 } : r)
  assert.deepEqual(keysOf(ignored, 'ignored'), ['tv:95480:s6'])
  // Ignore/mute controls discovery and ignored management, never hides a real MP subscription.
  assert.ok(keysOf(ignored, 'subscribed').includes('tv:95480:s6'))
  assert.ok(!keysOf(ignored, 'released').includes('tv:95480:s6'))
  assert.equal(runOwned(ignored, 'subscribed').tabs.ignored, 1)
  const muted = ownedRows.map(r => r.item_key === 'tv:95480:s6' ? { ...r, family_muted: true } : r)
  assert.deepEqual(keysOf(muted, 'ignored'), ['tv:95480:s6'])
  assert.ok(keysOf(muted, 'subscribed').includes('tv:95480:s6'))
  assert.ok(!keysOf(muted, 'released').includes('tv:95480:s6'))
})

test('faceted counts agree for owned data under every tab, type, library and search', () => {
  for (const tab of ['calendar', 'upcoming', 'released', 'subscribed', 'ignored', 'premiere']) {
    for (const type of ['all', 'movie', 'tv']) {
      for (const lib of ['all', '外语影片', '外语剧集']) {
        for (const search of ['', '流人', '未入库', '已入库']) {
          const run = (t, m, l) => runOwned(ownedRows, t, {}, m, l, search)
          const r = run(tab, type, lib)
          for (const key of ['upcoming', 'released', 'premiere', 'subscribed', 'ignored'])
            assert.equal(r.tabs[key], run(key, type, lib).list.length, [tab, key, type, lib, search])
          for (const key of ['all', 'movie', 'tv'])
            assert.equal(r.types[key], run(tab, key, lib).list.length, [tab, key, type, lib, search])
          for (const key of ['外语影片', '外语剧集'])
            assert.equal(r.libraries[key] || 0, run(tab, type, key).list.length, [tab, key, type, lib, search])
        }
      }
    }
  }
})

test('subscription progress text covers partial, complete, unknown, movie and unmatched cards', () => {
  const partial = { status: 'ok', media_type: 'tv', owned_count: 2, total_known: true, total_episodes: 8,
    complete: false, missing_count: 6, missing_episodes: [3, 4, 5, 6, 7, 8], conflict: false, out_of_range: false, unreliable_range: false }
  assert.equal(subscriptionProgressText(partial), '已入库 2/8 集')
  assert.equal(subscriptionProgressDetail(partial), '已入库 2/8 集 · 还缺 6 集（第 3-8 集）')
  assert.equal(subscriptionProgressText({ ...partial, owned_count: 8, complete: true, missing_count: 0, missing_episodes: [] }), '已收齐 8/8 集')
  assert.equal(subscriptionProgressText({ ...partial, total_known: false, total_episodes: 0, missing_count: null, missing_episodes: [] }),
    '已入库 2 集 · 总集数待定')
  assert.equal(subscriptionProgressText({ status: 'ok', media_type: 'movie', owned_count: 1 }), '已入库')
  assert.equal(subscriptionProgressText({ status: 'ok', media_type: 'movie', owned_count: 0 }), '未入库')
  assert.equal(subscriptionProgressText({ status: 'unverified', media_type: 'tv' }), '进度待核实')
  assert.equal(subscriptionProgressText({ status: 'unverified', media_type: 'tv' }, { match_status: 'unmatched' }), '待匹配 · 进度待核实')
  const conflict = subscriptionProgressDetail({ ...partial, conflict: true, missing_count: null, missing_episodes: [] })
  assert.ok(!conflict.includes('已收齐'))
  assert.ok(conflict.includes('暂不判定收齐'))
})

const sixteenRows = [
  ...[1, 2, 3, 4, 5].map(n => ({
    item_key: `movie:${n}`, title: `已订电影${n}`, media_type: 'movie', source_library: '外语影片',
    origin: 'sequel', bucket: 'released', release_date: '2026-12-01', poster_path: '/p', vote_average: 7, vote_count: 10,
    is_subscribed: 1, subscription_only: 0, is_owned: 0, is_ignored: 0,
  })),
  ...[6, 7, 8, 9, 10].map(n => ({
    item_key: `movie:${n}`, title: `独立订阅电影${n}`, media_type: 'movie', source_library: '',
    origin: 'subscription', bucket: 'tbd', release_date: '', poster_path: n === 10 ? '' : '/p',
    vote_average: 0, vote_count: 0, is_subscribed: 1, subscription_only: 1, is_owned: 0, is_ignored: 0,
    progress: { status: 'unverified', media_type: 'movie' },
  })),
  ...[11, 12, 13, 14].map(n => ({
    item_key: `tv:${n}:s1`, title: `已订剧集${n}`, media_type: 'tv', source_library: '外语剧集',
    origin: 'sequel', bucket: 'upcoming', release_date: '2027-06-01', poster_path: '/p', vote_average: 8, vote_count: 20,
    is_subscribed: 1, subscription_only: 0, is_owned: 0, is_ignored: 0,
  })),
  { item_key: 'tv:15:s1', title: '忽略的已订剧', media_type: 'tv', source_library: '日韩剧集',
    origin: 'subscription', bucket: 'tbd', release_date: '', poster_path: '', vote_average: 0, vote_count: 0,
    is_subscribed: 1, subscription_only: 1, is_owned: 0, is_ignored: 1,
    progress: { status: 'unverified', media_type: 'tv' } },
  { item_key: 'tv:16:s1', title: '静音的已订剧', media_type: 'tv', source_library: '',
    origin: 'subscription', bucket: 'tbd', release_date: '', poster_path: '', vote_average: 0, vote_count: 0,
    is_subscribed: 1, subscription_only: 1, is_owned: 0, family_muted: true,
    progress: { status: 'unverified', media_type: 'tv' } },
]

const discoveryRows = [
  { item_key: 'movie:101', title: '待补齐未订阅', media_type: 'movie', source_library: '外语影片',
    origin: 'sequel', bucket: 'released', release_date: '2026-11-01', poster_path: '/p', vote_average: 7, vote_count: 10,
    is_subscribed: 0, subscription_only: 0, is_owned: 0, is_ignored: 0 },
  { item_key: 'movie:102', title: '待补齐已订阅未入库', media_type: 'movie', source_library: '外语影片',
    origin: 'sequel', bucket: 'released', release_date: '2026-11-02', poster_path: '/p', vote_average: 7, vote_count: 10,
    is_subscribed: 1, subscription_only: 0, is_owned: 0, is_ignored: 0 },
  { item_key: 'movie:103', title: '已入库已订阅', media_type: 'movie', source_library: '外语影片',
    origin: 'sequel', bucket: 'released', release_date: '2026-11-03', poster_path: '/p', vote_average: 7, vote_count: 10,
    is_subscribed: 1, subscription_only: 0, is_owned: 1, is_ignored: 0 },
  { item_key: 'movie:104', title: '发现来源关闭的已订阅', media_type: 'movie', source_library: '外语影片',
    origin: 'sequel', bucket: 'released', release_date: '2026-11-04', poster_path: '/p', vote_average: 2, vote_count: 1,
    is_subscribed: 1, subscription_only: 0, is_owned: 0, is_ignored: 0, discovery_visible: 0 },
]

test('subscribed list stays complete and independent from discovery filters, ignore and mute', () => {
  const all = { today: '2026-12-29' }
  const strict = { today: '2026-12-29', future_days: 90, tv_past_days: 14, movie_past_days: 14,
    show_undated: false, minRating: 9, minVotes: 5000, relation: 'related', premiereScope: 'recent' }
  const a = selectItems(sixteenRows, 'subscribed', 'all', 'all', '', 'smart', all)
  const b = selectItems(sixteenRows, 'subscribed', 'all', 'all', '', 'smart', strict)
  assert.equal(a.list.length, 16)
  assert.deepEqual(a.list.map(r => r.item_key).sort(), b.list.map(r => r.item_key).sort())
  assert.equal(a.tabs.subscribed, 16)
  assert.equal(b.tabs.subscribed, 16)
  assert.deepEqual(a.types, { all: 16, movie: 10, tv: 6 })
  assert.equal(Object.values(a.libraries).reduce((x, y) => x + y, 0), 16)
  assert.equal(a.libraries[UNMATCHED_LIBRARY], 6)
  // Ignore/mute stay in the real MP subscription list and also remain manageable in ignored.
  assert.ok(a.list.some(r => r.item_key === 'tv:15:s1'))
  assert.ok(a.list.some(r => r.item_key === 'tv:16:s1'))
  const ignored = selectItems(sixteenRows, 'ignored', 'all', 'all', '', 'smart', all)
  assert.ok(ignored.list.some(r => r.item_key === 'tv:15:s1'))
  assert.ok(ignored.list.some(r => r.item_key === 'tv:16:s1'))
  // Search/type/library are the only filters that affect subscribed.
  assert.deepEqual(selectItems(sixteenRows, 'subscribed', 'movie', 'all', '独立', 'smart', strict).list.map(r => r.item_key).sort(),
    ['movie:10', 'movie:6', 'movie:7', 'movie:8', 'movie:9'])
  assert.deepEqual(selectItems(sixteenRows, 'subscribed', 'tv', 'all', '', 'smart', strict).list.map(r => r.item_key).sort(),
    ['tv:11:s1', 'tv:12:s1', 'tv:13:s1', 'tv:14:s1', 'tv:15:s1', 'tv:16:s1'])
  assert.deepEqual(selectItems(sixteenRows, 'subscribed', 'all', '外语影片', '', 'smart', strict).list.map(r => r.item_key).sort(),
    ['movie:1', 'movie:2', 'movie:3', 'movie:4', 'movie:5'])
  assert.equal(selectItems(sixteenRows, 'subscribed', 'all', UNMATCHED_LIBRARY, '', 'smart', strict).list.length, 6)
  // Subscription-only cards never add to discovery views/totals; non-owned subscribed can still be discovered.
  for (const tab of ['calendar', 'upcoming', 'released', 'tbd', 'premiere']) {
    const r = selectItems(sixteenRows, tab, 'all', 'all', '', 'smart', all)
    for (const row of r.list) assert.equal(Boolean(row.subscription_only), false, [tab, row.item_key])
    // Only the nine real discovery rows count; the seven subscription-only cards never do.
    assert.equal(r.tabs.total, 9)
  }
  const joined = sixteenRows.concat(discoveryRows)
  const released = selectItems(joined, 'released', 'all', 'all', '', 'smart', all)
  assert.ok(released.list.some(r => r.item_key === 'movie:101'))
  assert.ok(released.list.some(r => r.item_key === 'movie:102'))
  assert.ok(!released.list.some(r => r.item_key === 'movie:103'))
  assert.ok(!released.list.some(r => r.item_key === 'movie:104'))
  assert.ok(released.list.every(r => !r.subscription_only))
  const strictReleased = selectItems(joined, 'released', 'all', 'all', '', 'smart', strict)
  assert.deepEqual(strictReleased.list, [])
  assert.equal(selectItems(joined, 'subscribed', 'all', 'all', '', 'smart', strict).list.length, 19)
})
