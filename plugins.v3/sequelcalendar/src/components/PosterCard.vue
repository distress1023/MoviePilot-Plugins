<template>
  <article
    class="sc-card"
    :class="{ subscribed: item.is_subscribed, ignored: item.is_ignored || item.family_muted }"
    @click="emit('detail')"
  >
    <!-- 2:3 电影海报画框（零 backdrop-filter 锁死 60fps 滚动） -->
    <div class="sc-poster-frame" :data-title="item.title">
      <img
        v-if="src && src !== broken"
        :src="src"
        :alt="item.title"
        class="sc-poster-img"
        :loading="first ? 'eager' : 'lazy'"
        decoding="async"
        width="342"
        height="513"
        @error="broken = src"
      />

      <!-- 左上角唯一时间/数字版胶囊 -->
      <span class="sc-date-pill" :class="['tone-' + badge.tone, { 'is-soon': badge.isSoon }]">
        {{ badge.text }}
      </span>

      <!-- 右上角常态留白，仅已订阅态亮起精致紫勾微标 -->
      <span v-if="item.is_subscribed" class="sc-sub-dot" title="已在 MoviePilot 订阅">
        <v-icon icon="mdi-check" size="13" />
      </span>

      <!-- 海报底部 44% 自然暗角 + 无框元数据（左下季号/衍生词，右下淡金评分） -->
      <div class="sc-poster-scrim">
        <span class="sc-scrim-left">
          <span v-if="item.media_type === 'tv' && item.season_number > 0" class="sc-season-tag">
            S{{ String(item.season_number).padStart(2, '0') }}
          </span>
          <span v-if="subtleRelTag" class="sc-rel-word">{{ subtleRelTag }}</span>
        </span>
        <span v-if="item.vote_average > 0" class="sc-rating">
          <span class="sc-rating-star">★</span>{{ Number(item.vote_average).toFixed(1) }}
        </span>
      </div>

      <!-- 桌面端 Hover 平滑浮现操作栏（常态隐藏，彻底消灭满屏紫色按钮墙） -->
      <div class="sc-hover-actions" @click.stop>
        <template v-if="item.is_ignored || item.family_muted">
          <button
            type="button"
            class="sc-btn-sub is-restore"
            :disabled="busy"
            @click="emit('ignore', false)"
          >
            <v-icon icon="mdi-restore" size="14" />
            <span>{{ item.is_ignored ? '恢复' : '恢复系列' }}</span>
          </button>
        </template>
        <template v-else>
          <button
            v-if="!item.is_subscribed"
            type="button"
            class="sc-btn-sub"
            :disabled="busy"
            @click="emit('subscribe')"
          >
            <v-icon icon="mdi-plus" size="14" />
            <span>{{ busy ? '订阅中…' : '订阅' }}</span>
          </button>
          <div v-else class="sc-btn-done">
            <v-icon icon="mdi-check" size="14" />
            <span>已订阅</span>
          </div>
          <button
            type="button"
            class="sc-btn-ignore"
            title="忽略不追"
            :disabled="busy"
            @click="emit('ignore', true)"
          >
            <v-icon icon="mdi-eye-off-outline" size="14" />
          </button>
        </template>
      </div>

      <!-- 触屏降级：右下角克制快捷 + 圆钮（仅无 Hover 设备可见） -->
      <button
        v-if="!item.is_subscribed && !item.is_ignored && !item.family_muted"
        type="button"
        class="sc-touch-add"
        title="加入订阅"
        :disabled="busy"
        @click.stop="emit('subscribe')"
      >
        <v-icon icon="mdi-plus" size="16" />
      </button>
    </div>

    <!-- 海报下方极简两行文字（零按钮噪音） -->
    <div class="sc-card-info">
      <div class="sc-card-title" :title="title">{{ title }}</div>
      <div class="sc-card-sub" :title="cardSubTooltip(item)">{{ cardSubLine(item) }}</div>
    </div>
  </article>
</template>

<script setup>
import { computed, ref } from 'vue'
import { badgeInfo, displayTitle, cardSubLine, cardSubTooltip, posterUrl } from './calendar.js'

const props = defineProps({ item: Object, busy: Boolean, first: Boolean, day: Number })
const emit = defineEmits(['detail', 'subscribe', 'ignore'])
const badge = computed(() => badgeInfo(props.item, props.day))
const title = computed(() => displayTitle(props.item))
const subtleRelTag = computed(() => {
  if (props.item?.origin !== 'related') return ''
  return props.item?.relation_label || '衍生'
})
const small = window.devicePixelRatio <= 1 && navigator.connection?.saveData === true
const broken = ref(null)
const src = computed(() => posterUrl(props.item, small))
</script>

<style scoped>
.sc-card {
  content-visibility: auto;
  contain-intrinsic-size: auto 310px;
  position: relative;
  display: flex;
  flex-direction: column;
  height: 100%;
  min-width: 0;
  cursor: pointer;
}

.sc-poster-frame {
  position: relative;
  width: 100%;
  aspect-ratio: 2 / 3;
  border-radius: 12px;
  overflow: hidden;
  background: linear-gradient(155deg, rgba(64, 52, 98, 0.72), rgba(18, 22, 36, 0.92));
  border: 1px solid rgba(255, 255, 255, 0.08);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.34);
  transition: transform 0.28s cubic-bezier(0.22, 1, 0.36, 1),
              border-color 0.22s ease,
              box-shadow 0.28s cubic-bezier(0.22, 1, 0.36, 1);
}
.sc-poster-frame::before {
  content: attr(data-title);
  position: absolute;
  inset: 20% 10%;
  display: grid;
  place-items: center;
  text-align: center;
  font-size: 13px;
  color: rgba(236, 231, 255, 0.85);
  overflow: hidden;
  overflow-wrap: anywhere;
}
.sc-card:hover .sc-poster-frame {
  transform: translateY(-4px);
  border-color: rgba(167, 139, 250, 0.48);
  box-shadow: 0 14px 30px rgba(0, 0, 0, 0.52), 0 0 0 1px rgba(167, 139, 250, 0.16);
}

.sc-poster-img {
  position: relative;
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
  color: transparent;
  transition: transform 0.45s cubic-bezier(0.22, 1, 0.36, 1);
}
.sc-card:hover .sc-poster-img {
  transform: scale(1.035);
}

/* 左上角唯一暗透时间胶囊（无 backdrop-filter，靠高质感暗底+1px微光边保 60fps） */
.sc-date-pill {
  position: absolute;
  top: 8px;
  left: 8px;
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 8px;
  border-radius: 6px;
  font-size: 11px;
  font-weight: 500;
  line-height: 1.25;
  font-variant-numeric: tabular-nums;
  color: rgba(255, 255, 255, 0.92);
  background: rgba(12, 12, 18, 0.78);
  border: 1px solid rgba(255, 255, 255, 0.13);
}
.sc-date-pill.is-soon::before {
  content: "";
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: #c084fc;
  box-shadow: 0 0 8px #a855f7;
}
.sc-date-pill.tone-hot::before {
  background: #f87171;
  box-shadow: 0 0 8px #ef4444;
}
.sc-date-pill.tone-digital {
  color: #67e8f9;
  background: rgba(8, 38, 48, 0.86);
  border-color: rgba(103, 232, 249, 0.34);
}

/* 右上角已订阅极简微标 */
.sc-sub-dot {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: rgba(139, 92, 246, 0.92);
  border: 1px solid rgba(255, 255, 255, 0.25);
  color: #fff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.4);
}

/* 海报底部自然暗角 + 无框元数据 */
.sc-poster-scrim {
  position: absolute;
  inset: auto 0 0 0;
  height: 44%;
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 6px;
  padding: 10px 10px 8px;
  background: linear-gradient(to top, rgba(10, 10, 16, 0.9) 0%, rgba(10, 10, 16, 0.36) 55%, transparent 100%);
  transition: opacity 0.2s ease;
  pointer-events: none;
}
.sc-scrim-left {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  overflow: hidden;
}
.sc-season-tag {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: rgba(255, 255, 255, 0.92);
  flex-shrink: 0;
}
.sc-rel-word {
  font-size: 10.5px;
  font-weight: 500;
  color: rgba(196, 181, 253, 0.9);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sc-rating {
  font-size: 11.5px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: rgba(255, 255, 255, 0.92);
  flex-shrink: 0;
}
.sc-rating-star {
  color: #f5c451;
  margin-right: 2px;
}

/* 桌面端 Hover 平滑浮现操作栏 */
.sc-hover-actions {
  position: absolute;
  inset: auto 8px 8px 8px;
  display: flex;
  gap: 6px;
  opacity: 0;
  transform: translateY(7px);
  pointer-events: none;
  transition: opacity 0.2s ease, transform 0.24s cubic-bezier(0.22, 1, 0.36, 1);
}
.sc-card:hover .sc-hover-actions,
.sc-card:focus-within .sc-hover-actions {
  opacity: 1;
  transform: translateY(0);
  pointer-events: auto;
}
.sc-card:hover .sc-poster-scrim,
.sc-card:focus-within .sc-poster-scrim {
  opacity: 0;
}

.sc-btn-sub {
  flex: 1;
  height: 31px;
  border-radius: 8px;
  border: 1px solid rgba(167, 139, 250, 0.42);
  background: rgba(139, 92, 246, 0.88);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
  cursor: pointer;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.16);
  transition: background-color 0.16s ease, transform 0.1s ease;
}
.sc-btn-sub:hover:not(:disabled) {
  background: #8b5cf6;
}
.sc-btn-sub:active:not(:disabled) {
  transform: scale(0.97);
}
.sc-btn-sub:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.sc-btn-sub.is-restore {
  background: rgba(59, 130, 246, 0.85);
  border-color: rgba(147, 197, 253, 0.4);
}
.sc-btn-done {
  flex: 1;
  height: 31px;
  border-radius: 8px;
  border: 1px solid rgba(52, 211, 153, 0.32);
  background: rgba(16, 48, 38, 0.88);
  color: #6ee7b7;
  font-size: 12px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 4px;
}
.sc-btn-ignore {
  width: 31px;
  height: 31px;
  border-radius: 8px;
  border: 1px solid rgba(255, 255, 255, 0.16);
  background: rgba(16, 16, 24, 0.86);
  color: rgba(255, 255, 255, 0.72);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.sc-btn-ignore:hover:not(:disabled) {
  background: rgba(48, 46, 66, 0.94);
  color: #fff;
}

/* 触屏设备右下角快捷 + 圆钮 */
.sc-touch-add {
  display: none;
  position: absolute;
  right: 8px;
  bottom: 8px;
  width: 28px;
  height: 28px;
  border-radius: 50%;
  border: 1px solid rgba(167, 139, 250, 0.45);
  background: rgba(139, 92, 246, 0.88);
  color: #fff;
  place-items: center;
  cursor: pointer;
}
@media (hover: none) {
  .sc-hover-actions { display: none; }
  .sc-touch-add { display: grid; }
}

/* 海报下方极简两行文字 */
.sc-card-info {
  padding: 9px 2px 0;
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}
.sc-card-title {
  font-size: 13.5px;
  font-weight: 600;
  line-height: 18px;
  color: rgba(255, 255, 255, 0.92);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.sc-card:hover .sc-card-title {
  color: #c4b5fd;
}
.sc-card-sub {
  font-size: 11.5px;
  line-height: 16px;
  min-height: 16px;
  color: rgba(255, 255, 255, 0.48);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
</style>
