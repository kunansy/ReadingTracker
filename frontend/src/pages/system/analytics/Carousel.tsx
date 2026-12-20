import { useEffect, useRef, type KeyboardEvent, type ReactNode } from "react";

const SETTLE_MS = 120;
const SWIPE_START_MS = 1000;
const SWIPE_MOMENTUM_MS = 400;

interface CarouselSlide {
  id: string;
  title: string;
}

interface CarouselProps {
  label: string;
  slides: readonly CarouselSlide[];
  activeId: string;
  onChange: (id: string) => void;
  /** Called for the active slide only: the other panels stay empty until they are opened. */
  children: (slide: CarouselSlide) => ReactNode;
}

function scrollBehavior(): ScrollBehavior {
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
}

export function Carousel({ label, slides, activeId, onChange, children }: CarouselProps) {
  const trackRef = useRef<HTMLDivElement | null>(null);
  const tabsRef = useRef<HTMLDivElement | null>(null);
  const isFirstRender = useRef(true);
  const activeIndex = Math.max(
    0,
    slides.findIndex((slide) => slide.id === activeId),
  );

  useEffect(() => {
    const track = trackRef.current;
    const isAnimated = !isFirstRender.current;
    isFirstRender.current = false;
    if (!track) {
      return;
    }
    const show = (animate: boolean) => {
      const left = activeIndex * track.clientWidth;
      if (track.clientWidth && Math.abs(track.scrollLeft - left) >= 1) {
        track.scrollTo({ left, behavior: animate ? scrollBehavior() : "auto" });
      }
    };
    show(isAnimated);

    // A resize changes the width of a panel and leaves the track between two of them.
    const observer = new ResizeObserver(() => show(false));
    observer.observe(track);
    return () => observer.disconnect();
  }, [activeIndex]);

  // A swipe moves the track by itself: the slide it settles on becomes the active one.
  // The browser also moves it, when it snaps again after a resize: that is undone.
  useEffect(() => {
    const track = trackRef.current;
    if (!track) {
      return;
    }
    let timer: ReturnType<typeof setTimeout> | undefined;
    let swipeUntil = 0;
    let isSwipe = false;

    const settle = () => {
      const wasSwipe = isSwipe;
      isSwipe = false;
      if (!track.clientWidth) {
        return;
      }
      const index = Math.round(track.scrollLeft / track.clientWidth);
      const slide = slides[index];
      if (!slide || slide.id === activeId) {
        return;
      }
      if (wasSwipe) {
        onChange(slide.id);
      } else {
        track.scrollTo({ left: activeIndex * track.clientWidth, behavior: "auto" });
      }
    };
    const onTouch = (event: Event) => {
      swipeUntil = event.timeStamp + SWIPE_START_MS;
    };
    const onScroll = (event: Event) => {
      if (event.timeStamp <= swipeUntil) {
        isSwipe = true;
        // Momentum keeps the track moving after the finger is gone.
        swipeUntil = event.timeStamp + SWIPE_MOMENTUM_MS;
      }
      clearTimeout(timer);
      timer = setTimeout(settle, SETTLE_MS);
    };

    const touches = ["pointerdown", "touchstart", "touchmove", "wheel"] as const;
    for (const name of touches) {
      track.addEventListener(name, onTouch, { passive: true });
    }
    track.addEventListener("scroll", onScroll, { passive: true });
    return () => {
      clearTimeout(timer);
      for (const name of touches) {
        track.removeEventListener(name, onTouch);
      }
      track.removeEventListener("scroll", onScroll);
    };
  }, [slides, activeId, activeIndex, onChange]);

  const go = (index: number) => {
    const slide = slides[(index + slides.length) % slides.length];
    if (slide) {
      onChange(slide.id);
    }
  };

  const onTabKeyDown = (event: KeyboardEvent) => {
    // Alt+Left is the Back of the browser.
    if (event.metaKey || event.altKey || event.ctrlKey) {
      return;
    }
    const moves: Record<string, number> = {
      ArrowLeft: activeIndex - 1,
      ArrowRight: activeIndex + 1,
      Home: 0,
      End: slides.length - 1,
    };
    const next = moves[event.key];
    if (next === undefined) {
      return;
    }
    event.preventDefault();
    const index = (next + slides.length) % slides.length;
    go(index);
    tabsRef.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[index]?.focus();
  };

  const active = slides[activeIndex];

  return (
    <section className="carousel" aria-roledescription="carousel" aria-label={label}>
      <div className="carousel__header">
        <button
          type="button"
          className="carousel__arrow"
          aria-label="Previous chart"
          onClick={() => go(activeIndex - 1)}
        >
          &#x2190;
        </button>
        <h3 className="carousel__title" aria-live="polite">
          {active?.title}
        </h3>
        <button
          type="button"
          className="carousel__arrow"
          aria-label="Next chart"
          onClick={() => go(activeIndex + 1)}
        >
          &#x2192;
        </button>
      </div>

      <div ref={tabsRef} className="carousel__tabs" role="tablist" aria-label={`${label} charts`}>
        {slides.map((slide, index) => (
          <button
            key={slide.id}
            type="button"
            role="tab"
            id={`chart-tab-${slide.id}`}
            className="carousel__tab"
            aria-selected={index === activeIndex}
            aria-controls={`chart-panel-${slide.id}`}
            tabIndex={index === activeIndex ? 0 : -1}
            onClick={() => go(index)}
            onKeyDown={onTabKeyDown}
          >
            {slide.title}
          </button>
        ))}
      </div>

      <div ref={trackRef} className="carousel__track">
        {slides.map((slide, index) => (
          <div
            key={slide.id}
            role="tabpanel"
            id={`chart-panel-${slide.id}`}
            className="carousel__panel slide"
            aria-labelledby={`chart-tab-${slide.id}`}
            inert={index !== activeIndex}
          >
            {index === activeIndex ? (
              children(slide)
            ) : (
              <p className="slide__placeholder">{slide.title}</p>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
