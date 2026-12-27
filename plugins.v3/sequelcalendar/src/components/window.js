// Keep viewport arithmetic in CSS pixels, including at fractional OS scaling.
const clamp = (v, lo, hi) => Math.max(Math.min(lo, hi), Math.min(hi, Math.round(v)))
export function fitWindow(rect, vw, vh) {
  const w = clamp(rect.w, 760, Math.max(1, vw - 48))
  const h = clamp(rect.h, 460, Math.max(1, vh - 64))
  return { w, h, left: Math.max(12, Math.min(vw - w - 12, rect.left)), top: Math.max(12, Math.min(vh - h - 12, rect.top)) }
}

export function resizeWindow(r, dx, dy, vw, vh) {
  const next = { ...r }
  const right = r.left + r.w, bottom = r.top + r.h
  if (r.dir.includes('e')) next.w = Math.min(r.w + dx, vw - r.left - 12)
  if (r.dir.includes('w')) next.w = Math.min(r.w - dx, right - 12)
  if (r.dir.includes('s')) next.h = Math.min(r.h + dy, vh - r.top - 12)
  if (r.dir === 'n') next.h = Math.min(r.h - dy, bottom - 12)
  const size = fitWindow(next, vw, vh)
  if (r.dir.includes('w')) size.left = right - size.w
  if (r.dir === 'n') size.top = bottom - size.h
  return fitWindow(size, vw, vh)
}

export function windowSize(raw, vw, vh) {
  const saved = Number.isFinite(raw?.w) && Number.isFinite(raw?.h) && raw.w >= 760 && raw.h >= 460
  return fitWindow({
    left: 12, top: 12,
    w: vw <= 760 ? vw : saved ? raw.w : Math.min(vw * .92, 1408),
    h: vw <= 760 ? vh : saved ? raw.h : Math.min(vh * .84, 1040),
  }, vw, vh)
}

// Preserve inline values and !important without resetting unrelated host styles.
export function protectStyles(node, names) {
  if (!node) return () => {}
  const values = names.map(k => [k, node.style.getPropertyValue(k), node.style.getPropertyPriority(k)])
  return () => {
    for (const [k, value, priority] of values) {
      if (value) node.style.setProperty(k, value, priority)
      else node.style.removeProperty(k)
    }
  }
}

export function lockHost(root) {
  const card = root?.closest('.v-card-text')
  const restore = protectStyles(card, ['overflow-x', 'overflow-y'])
  card?.style.setProperty('overflow', 'hidden', 'important')
  return restore
}
