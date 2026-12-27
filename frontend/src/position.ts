export type Position = { id: number; title: string; page: number; pages: number; offset: number }
const prefix = 'bookworm.position.'

export function readPosition(id?: number): Position | null {
  try {
    const key = id ?? Number(localStorage.getItem('bookworm.lastBook'))
    const value = JSON.parse(localStorage.getItem(prefix + key) || 'null')
    if (value?.id === key && typeof value.title === 'string' &&
        Number.isSafeInteger(value.page) && value.page >= 1 && value.page <= value.pages &&
        Number.isFinite(value.offset) && value.offset >= 0 && value.offset <= 1) return value
  } catch { /* Storage is optional in private sessions. */ }
  return null
}

export function savePosition(value: Position) {
  try {
    localStorage.setItem(prefix + value.id, JSON.stringify(value))
    localStorage.setItem('bookworm.lastBook', String(value.id))
  } catch { /* The reader still works without local storage. */ }
}
