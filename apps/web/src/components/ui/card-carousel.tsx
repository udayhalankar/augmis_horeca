"use client";
import {Children, useCallback, useEffect, useRef, useState, type ReactNode} from 'react';
import {ChevronLeft, ChevronRight} from 'lucide-react';

/** Shows cards in pages of `rows` rows. Columns follow the available width; extra pages
 * are reached with the arrow buttons (or by swiping on touch screens). Every card stays
 * in the document, so search, keyboard focus and assistive technology still reach it. */
export function CardCarousel({children, rows = 2, minCardWidth = 240, gap = 12, label = 'Cards', className = ''}: {
  children: ReactNode; rows?: number; minCardWidth?: number; gap?: number; label?: string; className?: string;
}) {
  const track = useRef<HTMLDivElement>(null);
  const [columns, setColumns] = useState(4);
  const [page, setPage] = useState(0);
  const cards = Children.toArray(children);

  useEffect(() => {
    const element = track.current;
    if (!element) return;
    const measure = () => {
      const width = element.clientWidth;
      if (width) setColumns(Math.max(1, Math.floor((width + gap) / (minCardWidth + gap))));
    };
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, [gap, minCardWidth]);

  const perPage = columns * rows;
  const pages: ReactNode[][] = [];
  for (let index = 0; index < cards.length; index += perPage) pages.push(cards.slice(index, index + perPage));
  const pageCount = Math.max(1, pages.length);
  const current = Math.min(page, pageCount - 1);

  const go = useCallback((next: number) => {
    const element = track.current;
    if (!element) return;
    const target = Math.max(0, Math.min(next, pageCount - 1));
    element.scrollTo({left: target * element.clientWidth, behavior: 'smooth'});
    setPage(target);
  }, [pageCount]);
  const onScroll = () => {
    const element = track.current;
    if (!element || !element.clientWidth) return;
    const visible = Math.round(element.scrollLeft / element.clientWidth);
    if (visible !== current) setPage(visible);
  };
  const first = current * perPage + 1, last = Math.min(cards.length, (current + 1) * perPage);

  return <section className="ui-carousel" aria-label={label} aria-roledescription="carousel">
    {pageCount > 1 && <div className="ui-carousel-controls">
      <span className="ui-carousel-count" aria-live="polite">{first}–{last} of {cards.length}</span>
      <div className="ui-carousel-dots" aria-hidden="true">{pages.map((_, index) => <span key={index} className={index === current ? 'is-active' : ''}/>)}</div>
      <button type="button" className="ui-carousel-arrow" aria-label={`Previous ${label.toLowerCase()}`} disabled={current === 0} onClick={() => go(current - 1)}><ChevronLeft aria-hidden="true"/></button>
      <button type="button" className="ui-carousel-arrow" aria-label={`Next ${label.toLowerCase()}`} disabled={current >= pageCount - 1} onClick={() => go(current + 1)}><ChevronRight aria-hidden="true"/></button>
    </div>}
    <div className="ui-carousel-track" ref={track} onScroll={onScroll}>
      {(pages.length ? pages : [[]]).map((group, index) => <div key={index} className={`ui-carousel-page ${className}`} role="group" aria-roledescription="slide" aria-label={`${index + 1} of ${pageCount}`}
        style={{gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`, gap}}>{group}</div>)}
    </div>
  </section>;
}
