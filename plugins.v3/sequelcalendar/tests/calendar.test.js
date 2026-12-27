import test from 'node:test'
import assert from 'node:assert/strict'
import { savedSize, selectItems, posterUrl, badgeInfo } from '../src/components/calendar.js'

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

test('only explicit zero selects all', () => {
  assert.deepEqual([null, '', ' ', '0', '100', '50', 'NaN'].map(savedSize), [50, 50, 50, 0, 100, 50, 50])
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
test('poster proxy and countdown', () => {
  const it = { poster_path: '/test.jpg' }
  assert.match(posterUrl(it), /w342%2Ftest\.jpg&cache=true/)
  assert.match(posterUrl(it, true), /w185/)
  assert.equal(posterUrl({}), '')
  assert.equal(badgeInfo(rows[0], new Date(2025, 0, 1).getTime()).text, '今日上映')
  assert.equal(badgeInfo(rows[3]).text, '已续订')
})

const actual = rows.map(i => ({ ...i, origin: 'sequel', poster_path: '/p', vote_count: 8 }))
actual.push({ ...actual[2], origin: 'related', title: '衍生剧', vote_count: 0, vote_average: 0 })
actual.push({ ...actual[2], origin: 'premiere', title: '新番', vote_count: 0, vote_average: 0 })
actual.push({ ...actual[1], poster_path: ' ' }, { ...actual[1], release_date: '2028-02-31' })
const filter = (tab, opts = {}, type = 'all', lib = 'all') =>
  selectItems(actual, tab, type, lib, '', 'smart', { today: '2028-12-01', ...opts })

test('hidden pending and missing posters, exact dates, future vote exemption', () => {
  assert.equal(filter('upcoming').list.length, 2)
  assert.equal(filter('upcoming', { show_undated: true }).list.length, 4)
  const score = { minRating: 9, minVotes: 5000 }
  assert.equal(filter('upcoming', score).list.length, 2)
  assert.equal(filter('released', score).list.length, 0)
  assert.equal(filter('premiere', score).list.length, 1)
  assert.equal(filter('premiere', { future_days: 15 }).list.length, 0)
  assert.equal(filter('released', { today: '2029-01-01' }).list.length, 4)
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
test('family mute is independent of single ignore', () => {
  const group = actual.slice(0, 2).map(i => ({ ...i, family_muted: true }))
  const opts = { today: '2028-12-01' }
  const ignored = selectItems(group, 'ignored', 'all', 'all', '', 'smart', opts)
  assert.equal(ignored.tabs.released, 0)
  assert.equal(ignored.list.length, 2)
  assert.ok(ignored.list.every(i => !i.is_ignored))
})
