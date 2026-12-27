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
  assert.deepEqual(r.tabs, { total: 1, upcoming: 1, released: 0, tbd: 0, ignored: 1, subscribed: 0 })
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
