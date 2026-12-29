import { useEffect, useRef, useState } from 'react'
import { Document, Outline, Page, pdfjs } from 'react-pdf'
import 'react-pdf/dist/Page/TextLayer.css'
import 'react-pdf/dist/Page/AnnotationLayer.css'
import { readPosition, savePosition } from './position'
import Discussion from './discussion'

pdfjs.GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url).toString()
const options = { cMapUrl: '/pdf-assets/cmaps/', standardFontDataUrl: '/pdf-assets/standard_fonts/', wasmUrl: '/pdf-assets/wasm/' }

export default function Reader({id}: {id: number}) {
  const [saved] = useState(() => readPosition(id))
  const explicit = Number(new URLSearchParams(location.search).get('page'))
  const linked = Number.isSafeInteger(explicit) && explicit > 0
  const [page, setPage] = useState(linked ? explicit : saved?.page ?? 1)
  const [pages, setPages] = useState(0)
  const [title, setTitle] = useState(saved?.title || `Книга № ${id}`)
  const [width, setWidth] = useState(0)
  const [zoom, setZoom] = useState(1)
  const [outline, setOutline] = useState(false)
  const [discussion, setDiscussion] = useState(false)
  const [discussionOpened, setDiscussionOpened] = useState(false)
  const [hasOutline, setHasOutline] = useState(false)
  const viewport = useRef<HTMLDivElement>(null)
  const offset = useRef(linked ? 0 : saved?.offset ?? 0)
  const ready = useRef(false)
  useEffect(() => {
    const controller = new AbortController()
    fetch('/api/books/' + id, {signal: controller.signal}).then(async response => {
      if (response.ok) {
        const book = await response.json()
        if (book.title) setTitle(book.title)
      }
    }).catch(() => {})
    const observer = new ResizeObserver(entries => {
      setWidth(Math.max(100, Math.min(1000, Math.floor(entries[0].contentRect.width - 32))))
    })
    if (viewport.current) observer.observe(viewport.current)
    return () => { observer.disconnect(); controller.abort() }
  }, [id, pages])

  function go(next: number) {
    if (next === page) return
    ready.current = false
    offset.current = 0
    setPage(next)
    if (linked) history.replaceState(null, '', location.pathname)
  }
  function remember() {
    const box = viewport.current
    if (!box || !pages || !ready.current) return
    offset.current = Math.max(0, Math.min(1, box.scrollTop / Math.max(1, box.scrollHeight - box.clientHeight)))
    savePosition({id, title, pages, page, offset: offset.current})
  }
  useEffect(() => { remember() }, [title])
  return <div className="reader">
    <header><a href="/">← Библиотека</a><strong>{title}</strong>
      {hasOutline && <button aria-expanded={outline} aria-controls="reader-outline" className={outline ? 'outline-toggle active' : 'outline-toggle'} onClick={() => setOutline(!outline)}>Оглавление</button>}
      <button aria-expanded={discussion} aria-controls="reader-discussion" className={discussion ? 'active' : ''} onClick={() => {
        setDiscussionOpened(true)
        setDiscussion(!discussion)
      }}>На полях</button>
    </header>
      <Document className="reader-body" file={'/api/books/' + id + '/pdf'} options={options} loading="Открываем PDF…"
        error={<p role="alert">Не удалось открыть PDF. <a href="/">Вернуться в библиотеку</a></p>}
        onItemClick={({pageNumber}) => go(pageNumber)}
        onLoadSuccess={async pdf => {
          setPages(pdf.numPages)
          setPage(current => Math.min(current, pdf.numPages))
          setHasOutline(Boolean((await pdf.getOutline().catch(() => null))?.length))
        }}>
        {outline && <aside id="reader-outline" aria-label="Оглавление">
          <div className="outline-heading"><h2>Оглавление</h2><button aria-label="Закрыть оглавление" onClick={() => setOutline(false)}>×</button></div>
          <div className="outline-list"><Outline /></div>
        </aside>}
        <div className="paper-area" ref={viewport} onScroll={remember} tabIndex={0} aria-label="Страница книги">
        {width > 0 && pages > 0 && <Page key={page} pageNumber={page} width={Math.round(width * zoom)}
          loading="Открываем страницу…" onRenderSuccess={() => {
            const box = viewport.current!
            box.scrollTop = offset.current * Math.max(0, box.scrollHeight - box.clientHeight)
            ready.current = true
            remember()
          }} />}
        </div>
        {discussionOpened && <Discussion id={id} visible={discussion} close={() => setDiscussion(false)} onSourcePage={target => { if (target >= 1 && target <= pages) go(target) }} />}
      </Document>
    {pages > 0 && <footer aria-label="Навигация по книге">
      <button disabled={page <= 1} onClick={() => go(page - 1)}>← Назад</button>
      <span aria-live="polite">{page} / {pages}</span>
      <button disabled={page >= pages} onClick={() => go(page + 1)}>Далее →</button>
      <label>Масштаб <select value={zoom} onChange={e => setZoom(Number(e.target.value))}>
        {[0.75, 1, 1.25, 1.5, 2].map(n => <option key={n} value={n}>{n * 100}%</option>)}
      </select></label>
    </footer>}
  </div>
}
