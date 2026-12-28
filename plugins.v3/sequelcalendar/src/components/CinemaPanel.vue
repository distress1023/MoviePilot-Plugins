<template>
  <div class="cinema">
    <div class="scene">
      <svg class="orbits" aria-hidden="true" viewBox="0 0 400 260" fill="none" stroke="currentColor">
        <g transform="rotate(-32 230 130)">
          <ellipse cx="230" cy="130" rx="226" ry="65"/><ellipse cx="230" cy="130" rx="221" ry="94"/>
          <ellipse cx="230" cy="130" rx="216" ry="121"/><circle cx="230" cy="130" r="151"/>
          <circle cx="230" cy="65" r="3" fill="currentColor"/><circle cx="123" cy="235" r="4" fill="currentColor"/>
        </g>
        <path fill="currentColor" d="M278 80l3 12 12 3-12 3-3 12-3-12-12-3 12-3z"/>
      </svg>
      <img v-if="film.backdrop" class="still" decoding="async" alt=""
        :src="posterUrl({ poster_path: film.backdrop }, 'wide')" @error="$event.target.hidden = true" />
      <div class="cover">
        <img :src="posterUrl(item)" alt="" width="160" height="240" @error="$event.target.hidden = true" />
      </div>
      <div class="identity">
        <div class="eyebrow">
          <span>{{ item.relation_label || (isTv ? '剧集新季' : '电影续集') }}</span>
          <span v-if="item.source_library">{{ item.source_library }}</span>
          <span v-if="item.origin === 'premiere' && item.vote_count === 0">暂无评分</span>
            <strong v-else-if="item.vote_average > 0">★ {{ Number(item.vote_average).toFixed(1) }}
            <small v-if="item.vote_count">{{ item.vote_count.toLocaleString() }} 人</small>
          </strong>
        </div>
        <h3 id="sc-detail-title">{{ displayTitle(item) }}</h3>
        <div v-if="item.original_title && item.original_title !== item.title" class="original">{{ item.original_title }}</div>
        <div class="facts">
          <span>{{ item.release_date || '待定档' }}</span>
          <span v-if="badgeInfo(item, day).isSoon" class="countdown">{{ badgeInfo(item, day).text }}</span>
          <span v-if="item.episode_count > 0">{{ item.episode_count }} 集</span>
          <span v-if="film.minutes">{{ isTv ? '每集约 ' : '' }}{{ film.minutes }} 分钟</span>
          <span v-if="film.genres?.length">{{ film.genres.join(' / ') }}</span>
        </div>
        <div class="links">
          <a class="trailer" :href="trailer" target="_blank" rel="noopener noreferrer">
            <svg width="14" height="14" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 2v12L14 8z" fill="currentColor"/></svg>
            {{ film.trailer ? '官方预告' : '预告与视频' }}
          </a>
          <a :href="url" target="_blank" rel="noopener noreferrer">TMDB ↗</a>
          <span v-if="item.digital_date" class="digital">数字版 {{ item.digital_date }}</span>
        </div>
      </div>
    </div>
    <div class="story">
      <div>
        <div class="origin"><i />{{ item.source_titles || item.family_name || item.collection_name || '剧情简介' }}</div>
        <p v-if="progressText" class="progress-line"><span class="series-label">入库进度</span>{{ progressText }}</p>
        <p v-if="item.overview">{{ item.overview }}</p>
        <p v-else-if="film.synopsis"><span v-if="isTv" class="series-label">全剧简介</span>{{ film.synopsis }}</p>
        <p v-else>{{ item.overview === null || item.film === null ? '正在读取简介…' : '暂无剧情简介' }}</p>
      </div>
      <div v-if="film.creators?.length || film.cast?.length" class="credits">
        <template v-if="film.creators?.length"><span>{{ isTv ? '主创' : '导演' }}</span><div>{{ film.creators.join(' · ') }}</div></template>
        <template v-if="film.cast?.length"><span>主演</span><div>{{ film.cast.join(' · ') }}</div></template>
      </div>
    </div>
    <section v-if="members.length || branches.length" class="family">
      <div class="family-head">
        <div class="family-title">
          <svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" aria-hidden="true">
            <path d="M1 6l9-4 9 4-9 4zM1 10l9 4 9-4M1 14l9 4 9-4"/>
          </svg>
          <strong>{{ item.family_name || item.collection_name || '系列作品' }}</strong>
        </div>
        <div v-if="members.length" class="fraction" :title="item.family_key.startsWith('tv:') ? 'Emby 有此季，未逐集检查' : 'Emby 已入库的系列电影'">
          <span class="meter"><i :style="{width: held / members.length * 100 + '%'}" /></span>
          <b>{{ held }}</b> / {{ members.length }} {{ item.family_key.startsWith('tv:') ? '季' : '部' }}已入库
        </div>
      </div>
      <div v-if="members.length && branches.length" class="branch-switch">
        <button type="button" :aria-pressed="!showRelated" @click="showRelated = false">正统系列</button>
        <button type="button" :aria-pressed="showRelated" @click="showRelated = true">关联作品</button>
      </div>
      <div ref="track" class="track" @wheel="slide">
        <div v-for="part in visible" :key="part.key" class="stop" :class="{ here: part.key === item.item_key, owned: part.owned }">
          <button type="button" class="miniature" :disabled="!part.openable" :title="part.title + ' · ' + part.state"
            @click="emit('open', part.row)">
            <span class="mini-cover">
              <span>{{ part.day?.slice(0,4) || '待定' }}</span>
              <img v-if="part.poster_path" loading="lazy" decoding="async" :src="posterUrl(part, true)"
                alt="" @error="$event.target.hidden = true" />
              <i v-if="part.owned">✓</i>
              <em v-else-if="part.key === item.item_key">当前</em>
            </span>
            <b>{{ part.title }}</b>
            <small>{{ part.state }}</small>
          </button>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup>
import { computed, ref, watch, nextTick } from 'vue'
import { badgeInfo, displayTitle, posterUrl, isOwnedRow, subscriptionProgressDetail } from './calendar.js'

const props = defineProps({ item: Object, rows: Array, today: String, day: Number, progress: Object })
const emit = defineEmits(['open'])
const film = computed(() => props.item.film || {})
const isTv = computed(() => props.item.media_type === 'tv')
const progressText = computed(() => {
  const progress = props.progress || props.item?.progress
  if (!props.item?.is_subscribed || !progress) return ''
  return subscriptionProgressDetail(progress, props.item)
})
const url = computed(() => 'https://www.themoviedb.org/' + (isTv.value ? 'tv/' : 'movie/') + props.item.tmdb_id)
const trailer = computed(() => film.value.trailer ? 'https://www.youtube.com/watch?v=' + film.value.trailer : url.value + '/videos')
const track = ref(null)
const showRelated = ref(props.item.origin === 'related')
const index = computed(() => new Map(props.rows.map(row => [row.item_key, row])))
function node(part) {
  const row = index.value.get(part.key)
  const state = part.owned ? '已入库' : row?.is_subscribed ? '已订阅'
    : row?.is_ignored || row?.family_muted ? '已忽略' : !part.day ? '待定档'
    : part.day > props.today ? part.day.slice(0, 7).replace('-', '.') + ' 上线' : '待补齐'
  return { ...part, row, state, openable: Boolean(row && !part.owned && part.key !== props.item.item_key) }
}
const members = computed(() => (props.item.members || []).map(node))
const held = computed(() => members.value.filter(m => m.owned).length)
const branches = computed(() => {
  const list = (props.item.branches || []).map(node).filter(p => p.row && !p.row.is_ignored && !p.row.family_muted
    && (!isOwnedRow(p.row) || p.row.item_key === props.item.item_key))
  if (props.item.origin === 'related' && (members.value.length || list.length)) list.unshift(node({
    key: props.item.item_key, title: props.item.title, poster_path: props.item.poster_path, day: props.item.release_date,
  }))
  return list
})
const visible = computed(() => !members.value.length || (showRelated.value && branches.value.length) ? branches.value : members.value)
watch(visible, async () => {
  await nextTick()
  const el = track.value
  if (!el) return
  const current = el.querySelector('.here')
  el.scrollLeft = current ? current.offsetLeft - (el.clientWidth - current.clientWidth) / 2 : 0
}, { immediate: true })
function slide(event) {
  const el = track.value
  if (event.ctrlKey || Math.abs(event.deltaX) >= Math.abs(event.deltaY)) return
  if (event.deltaY > 0 ? el.scrollLeft + el.clientWidth >= el.scrollWidth - 1 : el.scrollLeft <= 0) return
  event.preventDefault()
  el.scrollLeft += event.deltaY
}
</script>

<style scoped>
.cinema { flex:1; min-height:0; overflow:hidden auto; overscroll-behavior:contain; container-type:inline-size; overflow-wrap:anywhere; background: #181721 }
.scene {
  position:relative; display:flex; align-items:center; isolation:isolate; gap:26px; padding:30px 36px 22px;
  min-height:264px; background:radial-gradient(ellipse 65% 120% at 85% 10%,#65459280,transparent),#242035
}
.orbits { position:absolute; right:0; top:0; height:100%; max-width:80%; color:#ceb4ff3d; z-index:-3 }
.series-label { color:#bca9f2; margin-right:9px; font-size:12px }
.still { position:absolute; inset:0 0 0 auto; width:87%; height:100%; object-fit:cover; object-position: center 34%; z-index:-2; mask-image:linear-gradient(90deg,transparent,#000 35%) }
.scene::before {
  position:absolute; inset:0; content:''; z-index:-1;
  background:linear-gradient(0deg,#181721 0%,#18172163 38%,#18172112 92%),linear-gradient(90deg,#171420 0%,#171420e0 32%,#17142082 62%,#17142014 98%)
}
.cover { width:144px; flex:none; aspect-ratio:2/3; border-radius:12px; background:linear-gradient(147deg,#55456c,#22202e); overflow:hidden; box-shadow:0 12px 36px #05021366,0 0 0 1px #ffffff2e }
.cover img { width:100%; height:100%; object-fit:cover }
.identity { flex:1; min-width:0; padding-right:20px; text-shadow:0 1px 7px #0a0912aa }
.eyebrow,.facts,.links,.origin,.family-head,.family-title,.fraction,.links a,.branch-switch { display:flex; align-items:center }
.eyebrow,.facts,.links { flex-wrap:wrap; gap:6px 12px }
.eyebrow { font-size:12px; font-weight:550; color:#e7dcff }
.eyebrow span:first-child { border:1px solid #ebdeff40; padding:2px 8px; border-radius:6px; background:#bb91ff26 }
.eyebrow strong { color:#ffdb96; font-size:15px }
.eyebrow small { color:#faf3e0; font-size:11px; margin-left:3px; font-weight:450 }
.identity h3 { color:#fff; font-size:clamp(24px,3.9cqw,36px); font-weight:740; line-height:1.21; letter-spacing:.01em; margin:14px 0 4px; text-wrap:balance }
.original { color:#ddd8e9; font-size:14px; letter-spacing:.025em }
.facts { margin-top:15px; gap:4px 0; font-size:13px; color:#f2effc; font-variant-numeric:tabular-nums }
.facts span+span:before { content:'·'; margin:0 8px; color:#cdbbf0 }
.links { margin-top:19px; gap:10px 17px }
.links a { color:#f1eaff; font-size:12px; font-weight:600; gap:6px; text-decoration:none }
.links a:hover { color:white; text-decoration:underline }
.links .trailer { background:#ede6ff19; padding:6px 11px; border:1px solid #eee9ff42; border-radius:20px }
.countdown { color:#dbcaff }
.digital { font-size:12px; color:#99edce }
.story { display:flex; gap:26px; margin:0 36px; padding:6px 0 23px }
.story > div:first-child { flex:1 }
.story p { margin:9px 0 0; color:#d5d1df; font-size:13.5px; line-height:1.85; white-space:pre-line }
.origin { color:#c7b2ff; gap:9px; font-size:13px; font-weight:580 }
.origin i { width:3px; height:13px; flex:none; background:#be9fff; border-radius:3px }
.credits { flex:0 0 32%; padding-left:23px; border-left:1px solid var(--line); color:#ded9ea; line-height:1.7; font-size:12.5px }
.credits span { display:block; color:var(--hint); font-size:11.5px; margin:0 0 2px }
.credits div+span { margin-top:9px }
.family { margin:0 36px; padding:18px 0 10px; border-top:1px solid var(--line) }
.family-head { gap:7px 14px; flex-wrap:wrap; justify-content:space-between }
.family-title { gap:9px; font-size:15px }
.family-title svg { color:var(--violet); flex:none }
.fraction { font-size:12px; color:#bdb7d2; gap:4px; font-variant-numeric:tabular-nums }
.fraction b { color:#9ee1c5 }
.meter { width:80px; height:4px; background:#ffffff1c; border-radius:4px; margin-right:6px }
.meter i { display:block; height:100%; background:linear-gradient(90deg,#6ccaae,#a4edd4); border-radius:4px }
.branch-switch { gap:14px; margin-top:10px; font-size:12px; color:var(--hint) }
.branch-switch button[aria-pressed=true] { color:var(--violet); font-weight:600 }
.track { position:relative; display:flex; gap:24px; overflow:auto hidden; padding:14px 3px 8px; overscroll-behavior-x:contain }
.stop { flex:none; position:relative; width:82px }
.stop+.stop::before { content:''; position:absolute; width:16px; height:1px; background:#d9c8ff45; left:-20px; top:59px }
.miniature { width:100%; display:block; text-align:left }
.miniature:disabled { opacity:1; cursor:default }
.mini-cover { display:grid; place-items:center; position:relative; width:100%; aspect-ratio:2/3; border-radius:8px; background:linear-gradient(150deg,#36314b,#272431); overflow:hidden; color:var(--hint) }
.mini-cover img { position:absolute; inset:0; width:100%; height:100%; object-fit:cover }
.here .mini-cover,.miniature:not(:disabled):hover .mini-cover { outline:2px solid #c4acff; outline-offset:1px }
.mini-cover i,.mini-cover em { position:absolute; bottom:5px; right:5px; padding:1px 5px; font-weight:600; font-size:11px; line-height:16px; font-style:normal; border-radius:5px; color:#25193e; background:#dac5ff }
.mini-cover i { border-radius:50%; background:#95e7c8; color:#142922 }
.miniature b,.miniature small { display:block; overflow:hidden; white-space:nowrap; text-overflow:ellipsis }
.miniature b { margin-top:8px; color:#e1deea; font-size:12px; font-weight:550 }
.miniature small { font-size:11px; color:var(--hint); margin-top:2px }
.here small,.here b { color:#cebbff }
.owned small { color:#96dcc5 }
@container (max-width:640px) {
  .scene { min-height:210px; padding:21px 14px 14px; gap:15px }
  .cover { width:24% }
  .identity h3 { font-size:21px; margin-top:9px }
  .eyebrow,.links { gap:5px 8px }
  .eyebrow small { display:none }
  .facts,.links { margin-top:10px; font-size:12px }
  .original { font-size:12px }
  .story { display:block; padding-bottom:15px }
  .story,.family { margin-inline:16px }
  .credits { border:none; padding:10px 0 0; display:grid; grid-template-columns:auto 1fr; gap:5px 10px }
  .credits div+span { margin-top:0 }
}
@container (max-width:390px) {
  .cover { display:none }
  .scene { background:#211929 }
  .eyebrow span:nth-child(2) { display:none }
}
</style>
