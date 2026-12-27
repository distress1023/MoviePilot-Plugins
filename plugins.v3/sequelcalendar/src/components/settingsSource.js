// One source per dialog. Reuse an in-flight read when hover turns into a click.
// Only confirmed server values enter the cache, never a user's unfinished draft.
export function createSettingsSource(api) {
  function resource(path, project, ttl) {
    let pending = null, value = null, expires = 0
    function set(next) {
      pending = null
      value = next
      expires = Date.now() + ttl
    }
    function read() {
      if (value && Date.now() < expires) return Promise.resolve(value)
      if (pending) return pending
      const request = Promise.resolve().then(() => api.get('plugin/SequelCalendar/' + path))
        .then(res => {
          const result = res?.success && project(res.data)
          if (!result) throw new Error('settings')
          if (pending === request) set(result)
          return result
        }).finally(() => { if (pending === request) pending = null })
      pending = request
      return request
    }
    return { read, set }
  }
  const config = resource('config', data => data?.config && data, 30000)
  const libraries = resource('libraries', data =>
    Array.isArray(data?.available_libraries) && data.available_libraries, 300000)
  return {
    read: config.read,
    libraries: libraries.read,
    prime: () => { config.read().catch(() => {}) },
    saved: data => config.set(data ? { config: data } : null),
  }
}

export function settingsDraft(defaults, data) {
  const draft = { ...defaults }
  for (const k of Object.keys(defaults)) {
    if (data[k] != null) draft[k] = data[k]
  }
  const libs = data.libraries
  draft.libraries = [...(Array.isArray(libs) && libs.length ? libs : defaults.libraries)]
  return draft
}
