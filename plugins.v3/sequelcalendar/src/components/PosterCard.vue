<template>
  <article
    class="sc-card"
    :class="{ subscribed: item.is_subscribed }"
  >
    <!-- 2:3 海报区 -->
    <div class="sc-poster-wrap" @click="emit('detail')">
      <img
        v-if="src"
        :src="src"
        :alt="item.title"
        class="sc-poster"
        :loading="first ? 'eager' : 'lazy'"
        decoding="async" width="342" height="513"
      />
      <div v-else class="sc-poster-fallback">
        <v-icon :icon="item.media_type === 'tv' ? 'mdi-television-classic' : 'mdi-filmstrip'" size="28" />
        <span>{{ item.title }}</span>
      </div>

      <!-- 左上角倒计时角标 -->
      <span class="sc-tag-tl" :class="'tone-' + badge.tone">
        {{ badge.text }}
      </span>

      <!-- 右上角评分 -->
      <span v-if="item.vote_average > 0" class="sc-tag-tr">
        ★ {{ Number(item.vote_average).toFixed(1) }}
      </span>

      <!-- 左下角季号 -->
      <span v-if="item.media_type === 'tv' && item.season_number > 0" class="sc-tag-bl">
        S{{ String(item.season_number).padStart(2, '0') }}
      </span>

      <!-- 右下角已订阅勾 -->
      <span v-if="item.is_subscribed" class="sc-tag-br" title="已在 MoviePilot 订阅">
        <v-icon icon="mdi-check" size="13" />
      </span>
    </div>

    <!-- 海报下方极简信息（无重复文案，清晰展示日期/库内来源） -->
    <div class="sc-card-foot">
      <div class="sc-card-name" :title="title" @click="emit('detail')">
        {{ title }}
      </div>
      <div class="sc-card-meta" :title="cardSubTooltip(item)">
        {{ cardSubLine(item) }}
      </div>

      <div class="sc-card-ops">
        <template v-if="item.is_ignored">
          <button
            class="sc-op-btn sc-op-restore"
            :disabled="busy"
            @click="emit('ignore', false)"
          >
            <v-icon icon="mdi-restore" size="14" />
            <span>恢复显示</span>
          </button>
        </template>
        <template v-else>
          <button
            v-if="!item.is_subscribed"
            class="sc-op-btn sc-op-sub"
            :disabled="busy"
            @click="emit('subscribe')"
          >
            <v-icon icon="mdi-plus" size="14" />
            <span>{{ busy ? '订阅中...' : '订阅' }}</span>
          </button>
          <div v-else class="sc-op-done">
            <v-icon icon="mdi-check-circle-outline" size="14" />
            <span>已订阅</span>
          </div>
          <button
            class="sc-op-hide"
            title="忽略不追"
            :disabled="busy"
            @click="emit('ignore', true)"
          >
            <v-icon icon="mdi-eye-off-outline" size="14" />
          </button>
        </template>
      </div>
    </div>
  </article>
</template>

<script setup>
import { computed } from 'vue'
import { badgeInfo, displayTitle, cardSubLine, cardSubTooltip, posterUrl } from './calendar.js'

const props = defineProps({ item: Object, busy: Boolean, first: Boolean, day: Number })
const emit = defineEmits(['detail', 'subscribe', 'ignore'])
const badge = computed(() => badgeInfo(props.item, props.day))
const title = computed(() => displayTitle(props.item))
// Reuse warmed w342 URLs on desktop/HiDPI. Opt down only on low-DPR data-saving clients.
const small = window.devicePixelRatio <= 1 && navigator.connection?.saveData === true
const src = computed(() => posterUrl(props.item, small))
</script>

<style scoped>
.sc-card {
  content-visibility: auto;
  contain-intrinsic-size: auto 100px;
  height: 100%;
  overflow-clip-margin: 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.sc-poster-wrap {
  position: relative;
  width: 100%;
  aspect-ratio: 2 / 3;
  border-radius: 11px;
  overflow: hidden;
  background: rgba(var(--v-theme-on-surface), 0.07);
  cursor: pointer;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.24);
  transition: transform 0.18s ease;
}
.sc-poster-wrap:hover {
  transform: translateY(-3px);
}
.sc-poster {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  transition: transform 0.3s ease;
}
.sc-poster-wrap:hover .sc-poster {
  transform: scale(1.03);
}
.sc-poster-fallback {
  width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 14px;
  text-align: center;
  font-size: 12px;
  opacity: 0.72;
  background: linear-gradient(155deg, rgba(124, 77, 255, 0.24), rgba(15, 23, 42, 0.55));
}

/* 海报四角半透明标签 */
.sc-tag-tl,
.sc-tag-tr,
.sc-tag-bl,
.sc-tag-br {
  position: absolute;
  font-size: 10.5px;
  font-weight: 600;
  line-height: 1;
}
.sc-tag-tl {
  top: 7px;
  left: 7px;
  padding: 4px 7px;
  border-radius: 6px;
  color: #fff;
  background: rgba(15, 23, 42, 0.82);
}
.sc-tag-tl.tone-hot { background: rgba(239, 68, 68, 0.88); }
.sc-tag-tl.tone-soon { background: rgba(16, 185, 129, 0.86); }
.sc-tag-tl.tone-future { background: rgba(59, 130, 246, 0.82); }
.sc-tag-tl.tone-past { background: rgba(217, 119, 6, 0.84); }
.sc-tag-tl.tone-tbd { background: rgba(139, 92, 246, 0.82); }

.sc-tag-tr {
  top: 7px;
  right: 7px;
  padding: 4px 6px;
  border-radius: 6px;
  color: #fbbf24;
  background: rgba(15, 23, 42, 0.82);
}
.sc-tag-bl {
  bottom: 7px;
  left: 7px;
  padding: 3px 6px;
  border-radius: 5px;
  color: #fff;
  background: rgba(15, 23, 42, 0.78);
  letter-spacing: 0.03em;
}
.sc-tag-br {
  bottom: 7px;
  right: 7px;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: rgba(16, 185, 129, 0.92);
  color: #fff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

/* 海报下方信息 */
.sc-card-foot {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.sc-card-name {
  line-height: 19px;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  cursor: pointer;
}
.sc-card-name:hover {
  color: rgb(var(--v-theme-primary));
}
.sc-card-meta {
  line-height: 17px;
  min-height: 17px;
  font-size: 11.5px;
  opacity: 0.58;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sc-card-ops {
  display: flex;
  align-items: center;
  gap: 5px;
  margin-top: 4px;
}
.sc-op-btn {
  flex: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  height: 27px;
  border-radius: 7px;
  border: none;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.sc-op-sub {
  background: rgba(var(--v-theme-primary), 0.16);
  color: rgb(var(--v-theme-primary));
}
.sc-op-sub:hover:not(:disabled) {
  background: rgb(var(--v-theme-primary));
  color: #fff;
}
.sc-op-restore {
  background: rgba(59, 130, 246, 0.15);
  color: #60a5fa;
}
.sc-op-done {
  flex: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  height: 27px;
  border-radius: 7px;
  font-size: 12px;
  font-weight: 600;
  background: rgba(16, 185, 129, 0.15);
  color: #34d399;
}
.sc-op-hide {
  width: 27px;
  height: 27px;
  border-radius: 7px;
  border: none;
  background: rgba(var(--v-theme-on-surface), 0.06);
  color: rgba(var(--v-theme-on-surface), 0.52);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color 0.15s, color 0.15s;
}
.sc-op-hide:hover {
  background: rgba(var(--v-theme-on-surface), 0.14);
  color: rgb(var(--v-theme-on-surface));
}
</style>
