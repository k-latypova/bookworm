import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query'
import './library.css'
import { readPosition } from './position'

const Reader = lazy(() => import('./reader'))

type Book = { id: number; title: string; author: string; page_count: number | null }
type BookPage = { items: Book[]; pages_num: number; total_items: number }
const bookTitle = (book: Book) => book.title.trim() || `Книга № ${book.id}`

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch('/api' + path, options)
  if (!response.ok) throw new Error(String(response.status))
  return response.json()
}

function BookDetails({ book, close }: {book: Book; close: () => void}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [title, setTitle] = useState(book.title)
  const [author, setAuthor] = useState(book.author)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const client = useQueryClient()
  useEffect(() => { dialog.current?.showModal() }, [])
  return <dialog ref={dialog} onClose={close}>
    <form onSubmit={async event => {
      event.preventDefault()
      setSaving(true)
      try {
        await request('/books/' + book.id, {
          method: 'PATCH', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({title: title.trim(), author: author.trim()}),
        })
        await client.invalidateQueries({queryKey: ['books']})
        close()
      } catch {
        setError('Не удалось сохранить изменения.')
        setSaving(false)
      }
    }}>
      <h2>Карточка книги</h2>
      <a href={'/books/' + book.id}>Открыть PDF</a>
      <label>Название<input value={title} onChange={e => setTitle(e.target.value)} /></label>
      <label>Автор<input value={author} onChange={e => setAuthor(e.target.value)} /></label>
      {book.page_count != null && <p>Страниц: {book.page_count}</p>}
      {error && <p role="alert">{error}</p>}
      <footer><button type="button" onClick={close}>Закрыть</button>
        <button className="primary" disabled={saving || !title.trim()}>Сохранить</button></footer>
    </form>
  </dialog>
}

function Library() {
  const [recent] = useState(() => readPosition())
  const [page, setPage] = useState(1)
  const [selected, setSelected] = useState<Book | null>(null)
  const [status, setStatus] = useState('')
  const [uploading, setUploading] = useState(false)
  const picker = useRef<HTMLInputElement>(null)
  const client = useQueryClient()
  const books = useQuery({
    queryKey: ['books', page],
    queryFn: ({signal}) => request<BookPage>(`/books/?page=${page}&page_size=12`, {signal}),
    retry: false,
  })

  async function upload(file?: File) {
    if (!file || uploading) return
    if (!file.size || !/\.pdf$/i.test(file.name)) {
      setStatus('Выберите непустой PDF-файл.')
      return
    }
    setUploading(true)
    setStatus(`Добавляем «${file.name}». Индексация может занять время.`)
    const form = new FormData()
    form.append('file', file)
    try {
      const saved = await request<Book & {indexed: boolean}>('/books/upload', {method: 'POST', body: form})
      setStatus(saved.indexed === false
        ? `Книга «${bookTitle(saved)}» сохранена. Индексация не завершена, поиск пока недоступен.`
        : `Добавлена книга «${bookTitle(saved)}».`)
      if (saved.indexed !== false) setSelected(saved)
    } catch (error) {
      setStatus(error instanceof Error && ['400', '413', '415', '422'].includes(error.message)
        ? 'Сервер отклонил файл. Проверьте формат и размер PDF.'
        : 'Загрузка не подтверждена. Проверьте библиотеку перед повторной попыткой.')
    } finally {
      await client.invalidateQueries({queryKey: ['books']})
      setUploading(false)
    }
  }

  return <>
    <header><span aria-hidden="true" className="bookmark">◧</span>BookWorm</header>
    <main onDragOver={e => { if (e.dataTransfer.types.includes('Files')) e.preventDefault() }}
      onDrop={e => { e.preventDefault(); void upload(e.dataTransfer.files[0]) }}>
      <section className="heading"><h1>Библиотека</h1>
        <button className="primary" disabled={uploading} onClick={() => picker.current?.click()}>＋ Загрузить PDF</button>
        <input hidden ref={picker} type="file" accept=".pdf,application/pdf" onChange={e => {
          void upload(e.target.files?.[0]); e.target.value = ''
        }} />
      </section>
      <p role="status">{status}</p>
      {books.isPending && <p>Открываем библиотеку…</p>}
      {books.isError && <p role="alert">Не удалось загрузить список книг. <button onClick={() => books.refetch()}>Повторить</button></p>}
      {books.data && <>
        {recent && books.data.total_items > 0 && <section className="resume">
          <div><h2>{recent.title}</h2><span>Страница {recent.page} из {recent.pages}</span></div>
          <a className="primary" href={'/books/' + recent.id}>Продолжить чтение</a>
        </section>}
        {books.data.total_items === 0 ? <section className="empty"><h2>Ваша первая книга</h2>
          <p>Перетащите PDF сюда или нажмите «Загрузить PDF».</p></section>
          : <ul>{books.data.items.map(book => <li key={book.id}>
            <a className="card" href={'/books/' + book.id}>
              <span className={'cover tone' + book.id % 4} aria-hidden="true">{bookTitle(book)}</span>
              <strong>{bookTitle(book)}</strong>{book.author && <small>{book.author}</small>}
            </a><button className="edit" onClick={() => setSelected(book)}>Изменить</button></li>)}</ul>}
      </>}
      {(page > 1 || (books.data?.pages_num ?? 0) > 1) && <nav aria-label="Страницы библиотеки">
        <button disabled={page === 1} onClick={() => setPage(page - 1)}>Назад</button>
        <span>Страница {page}</span>
        <button disabled={page >= (books.data?.pages_num ?? 0)} onClick={() => setPage(page + 1)}>Далее</button>
      </nav>}
    </main>
    {selected && <BookDetails book={selected} close={() => setSelected(null)} />}
  </>
}

const client = new QueryClient()
const route = /^\/books\/(\d+)\/?$/.exec(location.pathname)
createRoot(document.getElementById('root')!).render(<QueryClientProvider client={client}>
  {route ? <Suspense fallback="Открываем книгу…"><Reader id={Number(route[1])} /></Suspense> : <Library />}
</QueryClientProvider>)
