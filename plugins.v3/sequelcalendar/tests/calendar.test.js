import test from 'node:test'
import assert from 'node:assert/strict'
import { savedSize, selectItems, slicePremiereBench, posterUrl, badgeInfo } from '../src/components/calendar.js'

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

test('savedSize defaults to 0 (all virtual scroll) unless 50 or 100', () => {
  assert.deepEqual([null, '', ' ', '0', '100', '50', 'NaN'].map(savedSize), [0, 0, 0, 0, 100, 50, 0])
})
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
  assert.equal(pAll.premiereScopes.recent, 1)
  assert.equal(filter('premiere', { premiereScope: 'upcoming' }).list.map(x => x.title).join(','), '新番')
  assert.equal(filter('premiere', { premiereScope: 'recent' }).list.map(x => x.title).join(','), '近期高分电影')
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
