import { useCallback, useEffect, useRef, useState } from 'react'
import Markdown from 'react-markdown'

type Citation = {
  source_id: number; passage: string; page: number | null; page_label: string | null
  chapter_title: string | null; section_title: string | null; chapter_path: string[]
}
type Message = { citations?: Citation[]; id: number; text: string; author: 'user' | 'chat'; book_id: number; created_at: string }
type MessagePage = { items: Message[]; page: number; pages_num: number }
const pageSize = 20

async function history(bookId: number, page: number, signal?: AbortSignal): Promise<MessagePage> {
  const response = await fetch(`/api/messages?book_id=${bookId}&page=${page}&page_size=${pageSize}`, {signal})
  if (!response.ok) throw new Error('history')
  return response.json()
}

function messageError(status: number) {
  switch (status) {
    case 404: return 'Книга не найдена. Вернитесь в библиотеку.'
    case 409: return 'В книге не найдены материалы для ответа. Проверьте индексацию.'
    case 422: return 'Введите вопрос, содержащий текст.'
    case 502: return 'Не удалось получить ответ от помощника.'
    case 503: return 'Поиск по книге временно недоступен.'
    case 504: return 'Помощник не успел ответить.'
    default: return 'Не удалось подтвердить результат. Проверьте историю перед повторной отправкой.'
  }
}

export default function Discussion({id, close, visible, onSourcePage}: {id: number; close: () => void; visible: boolean; onSourcePage: (page: number) => void}) {
  const [items, setItems] = useState<Message[]>([])
  const [oldest, setOldest] = useState(1)
  const [loading, setLoading] = useState(true)
  const [loadingOlder, setLoadingOlder] = useState(false)
  const [draft, setDraft] = useState('')
  const [pending, setPending] = useState(false)
  const [historyError, setHistoryError] = useState(false)
  const [error, setError] = useState('')
  const [requestId, setRequestId] = useState('')
  const [uncertain, setUncertain] = useState(false)
  const list = useRef<HTMLDivElement>(null)
  const scrollBottom = useRef(true)
  const previousHeight = useRef<number | null>(null)
  const active = useRef(true)
  const sending = useRef(false)

  const refresh = useCallback(async (signal?: AbortSignal) => {
    setLoading(true)
    setHistoryError(false)
    try {
      const first = await history(id, 1, signal)
      const last = first.pages_num > 1 ? await history(id, first.pages_num, signal) : first
      if (!active.current) return false
      setItems(last.items)
      setOldest(last.page)
      setUncertain(false)
      scrollBottom.current = true
      return true
    } catch {
      if (active.current && !signal?.aborted) setHistoryError(true)
      return false
    } finally {
      if (active.current && !signal?.aborted) setLoading(false)
    }
  }, [id])

  useEffect(() => {
    active.current = true
    const controller = new AbortController()
    void refresh(controller.signal)
    return () => { active.current = false; controller.abort() }
  }, [refresh])

  useEffect(() => {
    const element = list.current
    if (!element) return
    if (previousHeight.current !== null) {
      element.scrollTop += element.scrollHeight - previousHeight.current
      previousHeight.current = null
    } else if (scrollBottom.current) {
      element.scrollTop = element.scrollHeight
      scrollBottom.current = false
    }
  }, [items, pending, loading])

  async function older() {
    if (loadingOlder || oldest <= 1) return
    setLoadingOlder(true)
    try {
      const result = await history(id, oldest - 1)
      if (!active.current) return
      previousHeight.current = list.current?.scrollHeight ?? null
      setItems(current => [...result.items, ...current])
      setOldest(result.page)
    } catch {
      if (active.current) setError('Не удалось загрузить предыдущие сообщения.')
    } finally {
      if (active.current) setLoadingOlder(false)
    }
  }

  async function send(event: React.FormEvent) {
    event.preventDefault()
    if (sending.current || !draft.trim() || uncertain || historyError || loading) return
    sending.current = true
    setPending(true)
    setError('')
    setRequestId('')
    scrollBottom.current = true
    try {
      const response = await fetch('/api/messages', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({book_id: id, text: draft}),
      })
      if (!active.current) return
      if (!response.ok) {
        setError(messageError(response.status))
        setRequestId(response.headers.get('X-Request-ID') || '')
        if (response.status >= 500) setUncertain(true)
        return
      }
      const saved: Message[] = await response.json()
      if (!active.current) return
      setItems(current => [...current, ...saved.filter(message => !current.some(existing => existing.id === message.id))])
      setDraft('')
    } catch {
      if (!active.current) return
      setError('Соединение прервалось. Проверьте историю перед повторной отправкой.')
      setUncertain(true)
    } finally {
      sending.current = false
      if (active.current) setPending(false)
    }
  }

  return <aside id="reader-discussion" className="discussion" aria-label="На полях" hidden={!visible}>
    <div className="discussion-heading"><h2>На полях</h2><button aria-label="Закрыть обсуждение" onClick={close}>×</button></div>
    <div className="discussion-messages" ref={list} aria-live="polite">
      {loading && <p>Загружаем историю…</p>}
      {historyError && <p role="alert">Не удалось загрузить историю. <button onClick={() => void refresh()}>Повторить</button></p>}
      {!loading && oldest > 1 && <button disabled={loadingOlder} onClick={() => void older()}>{loadingOlder ? 'Загружаем…' : 'Показать предыдущие'}</button>}
      {!loading && !historyError && items.length === 0 && <p className="discussion-empty">Задайте вопрос о книге или поделитесь своей мыслью.</p>}
      {items.map(item => <article key={item.id} className={'message ' + item.author}>
        <span className="message-author">{item.author === 'user' ? 'Вы' : 'Помощник'}</span>
        {item.author === 'chat' ? <Markdown skipHtml>{item.text}</Markdown> : <p>{item.text}</p>}
        {item.author === 'chat' && Boolean(item.citations?.length) && <details className="message-sources">
          <summary>????????? ({item.citations!.length})</summary>
          {item.citations!.map(source => <section key={source.source_id} className="message-source">
            <div className="source-heading">
              <strong>[{source.source_id}]</strong>
              {source.page !== null
                ? <button type="button" onClick={() => onSourcePage(source.page!)}>???????? PDF {source.page}</button>
                : <span>???????? ?? ???????</span>}
              {source.page_label && source.page_label !== String(source.page) && <small>? ?????: {source.page_label}</small>}
            </div>
            {(source.chapter_title || source.section_title) && <p className="source-location">
              {[source.chapter_title, source.section_title].filter(Boolean).join(' / ')}
            </p>}
            <blockquote>{source.passage}</blockquote>
          </section>)}
        </details>}
      </article>)}
      {pending && <p role="status">Помощник обдумывает вопрос…</p>}
    </div>
    <form className="discussion-composer" onSubmit={send}>
      <div className="discussion-scope">Контекст · Вся книга</div>
      {error && <p role="alert">{error} {requestId && <small>Код запроса: {requestId}</small>}</p>}
      {uncertain && <button type="button" disabled={loading} onClick={() => void refresh()}>Обновить историю</button>}
      <label htmlFor="question">Моя мысль или вопрос</label>
      <textarea id="question" value={draft} onChange={event => setDraft(event.target.value)} rows={3} placeholder="Что хочется прояснить?" />
      <button className="send-question" disabled={pending || loading || historyError || uncertain || !draft.trim()}>{pending ? 'Отправляем…' : 'Отправить'}</button>
    </form>
  </aside>
}
