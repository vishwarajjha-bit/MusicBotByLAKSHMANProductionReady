import {
  ArrowLeft,
  ArrowDown,
  Briefcase,
  Disc3,
  Headphones,
  Layers,
  Mic2,
  Radio,
  Scale,
  ShieldCheck,
  Sliders,
  Sparkles,
  Vibrate,
} from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { triggerHaptic } from '../utils/haptics';
import { LiquidButton } from './LiquidSurface';

interface AboutDeveloperViewProps {
  onBack: () => void;
}

interface ChapterFocusState {
  focus: number;
  direction: -1 | 0 | 1;
}

const CHAPTER_LABELS = [
  'Prologue',
  'The Architect',
  'Philosophy',
  'Experience',
  'Discipline',
  'Copyright',
] as const;

const CAPABILITIES = [
  {
    icon: Headphones,
    title: 'Continuous Personal Listening',
    detail:
      'Instant discovery and uninterrupted playback designed to flow smoothly from one mood to the next without dead silence.',
  },
  {
    icon: Mic2,
    title: 'Live Time-Synced Lyrics',
    detail:
      'Verse-by-verse lyrics that glide naturally with the melody in a frosted focal frame, built for effortless sing-along clarity.',
  },
  {
    icon: Radio,
    title: 'Group Voice Chat Companion',
    detail:
      'Shared listening spaces with respectful host controls, smooth song requests, and real-time room presence for everyone.',
  },
  {
    icon: Sliders,
    title: 'Sculpted Acoustic Equalizer',
    detail:
      'Tactile multi-band tone shaping and spatial warmth crafted to adapt effortlessly to earbuds, studio monitors, or late-night speakers.',
  },
  {
    icon: Vibrate,
    title: 'Calibrated Tactile Feedback',
    detail:
      'Subtle, weighted micro-haptics tuned to every gesture so playback controls feel grounded, physical, and unmistakably refined.',
  },
] as const;

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, value));
}

export function AboutDeveloperView({ onBack }: AboutDeveloperViewProps) {
  const sectionRefs = useRef<Array<HTMLElement | null>>([]);
  const lastActiveChapterRef = useRef<number>(0);

  const [reducedMotion, setReducedMotion] = useState<boolean>(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  });

  const [activeChapter, setActiveChapter] = useState<number>(0);
  const [focusStates, setFocusStates] = useState<ChapterFocusState[]>(() =>
    CHAPTER_LABELS.map((_, idx) => ({
      focus: idx === 0 ? 1 : 0.14,
      direction: idx === 0 ? 0 : 1,
    }))
  );

  useEffect(() => {
    window.scrollTo({ top: 0, behavior: 'auto' });
  }, []);

  useEffect(() => {
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return;
    const mq = window.matchMedia('(prefers-reduced-motion: reduce)');
    const onChange = () => setReducedMotion(mq.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  const recomputeFocus = useCallback(() => {
    if (reducedMotion) {
      setFocusStates(CHAPTER_LABELS.map(() => ({ focus: 1, direction: 0 })));
      return;
    }

    const vh = Math.max(window.innerHeight || 800, 320);
    const focalY = vh * 0.44;
    const falloffSpan = vh * 0.56;

    let bestIdx = 0;
    let bestFocus = -1;

    const nextStates: ChapterFocusState[] = CHAPTER_LABELS.map((_, idx) => {
      const el = sectionRefs.current[idx];
      if (!el) {
        return { focus: idx === 0 ? 1 : 0.12, direction: idx === 0 ? 0 : 1 };
      }

      const rect = el.getBoundingClientRect();
      const center = rect.top + rect.height * 0.5;
      const signedDelta = center - focalY;

      // Keep the active section razor-sharp whenever the focal band sits inside its body
      const insideFocalBand = rect.top <= focalY + vh * 0.1 && rect.bottom >= focalY - vh * 0.1;
      const rawDist = insideFocalBand ? 0 : Math.abs(signedDelta);
      const normalized = clamp(1 - rawDist / falloffSpan, 0, 1);
      // Smooth cubic ease for cinematic progressive reveal
      const focus = normalized * normalized * (3 - 2 * normalized);
      const direction: -1 | 0 | 1 = rawDist < 24 ? 0 : signedDelta > 0 ? 1 : -1;

      if (focus > bestFocus) {
        bestFocus = focus;
        bestIdx = idx;
      }

      return { focus, direction };
    });

    setFocusStates(nextStates);
    setActiveChapter(bestIdx);

    if (bestIdx !== lastActiveChapterRef.current) {
      lastActiveChapterRef.current = bestIdx;
      triggerHaptic('reveal');
    }
  }, [reducedMotion]);

  useEffect(() => {
    let rafId = 0;
    const schedule = () => {
      if (rafId) return;
      rafId = window.requestAnimationFrame(() => {
        rafId = 0;
        recomputeFocus();
      });
    };

    recomputeFocus();
    window.addEventListener('scroll', schedule, { passive: true });
    window.addEventListener('resize', schedule, { passive: true });

    return () => {
      if (rafId) window.cancelAnimationFrame(rafId);
      window.removeEventListener('scroll', schedule);
      window.removeEventListener('resize', schedule);
    };
  }, [recomputeFocus]);

  const jumpToChapter = (index: number) => {
    const target = sectionRefs.current[index];
    if (!target) return;
    triggerHaptic('selection');
    target.scrollIntoView({ behavior: reducedMotion ? 'auto' : 'smooth', block: 'center' });
  };

  const chapterStyle = (index: number) => {
    if (reducedMotion) {
      return {
        opacity: 1,
        filter: 'blur(0px)',
        transform: 'translate3d(0, 0px, 0) scale(1)',
      };
    }

    const state = focusStates[index] ?? { focus: 0.14, direction: 1 };
    const f = state.focus;
    const opacity = 0.14 + f * 0.86;
    const blurPx = Number(((1 - f) * 11.5).toFixed(2));
    const offsetY = Number((state.direction * (1 - f) * 34).toFixed(1));
    const scale = Number((0.945 + f * 0.055).toFixed(4));

    return {
      opacity,
      filter: `blur(${blurPx}px)`,
      transform: `translate3d(0, ${offsetY}px, 0) scale(${scale})`,
      willChange: 'opacity, filter, transform',
    };
  };

  return (
    <div data-testid="about-developer-view" className="relative mx-auto max-w-3xl pb-24">
      {/* Subtle Top Return Row */}
      <div className="mb-8 flex items-center justify-between gap-4">
        <LiquidButton
          type="button"
          variant="subtle"
          haptic="selection"
          onClick={onBack}
          className="h-11 min-h-[44px] px-4 rounded-full text-xs sm:text-sm font-medium"
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          <span>Back to Music</span>
        </LiquidButton>

        <span className="text-xs font-mono-tabular tracking-[0.18em] uppercase text-slate-400">
          {String(activeChapter + 1).padStart(2, '0')} / {String(CHAPTER_LABELS.length).padStart(2, '0')}
        </span>
      </div>

      {/* Subtle Floating Chapter Progression Rail on Desktop */}
      <aside
        aria-label="Story chapters"
        className="hidden xl:flex fixed right-7 top-1/2 -translate-y-1/2 z-30 flex-col items-end gap-3"
      >
        {CHAPTER_LABELS.map((label, idx) => {
          const isCurrent = activeChapter === idx;
          return (
            <button
              key={label}
              type="button"
              onClick={() => jumpToChapter(idx)}
              aria-label={`Jump to ${label}`}
              className="group flex items-center gap-2.5 cursor-pointer py-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 rounded-full px-1.5"
            >
              <span
                className={`text-[11px] font-medium tracking-wide transition-all duration-300 ${
                  isCurrent
                    ? 'text-white opacity-100 translate-x-0'
                    : 'text-slate-400 opacity-0 group-hover:opacity-80 translate-x-1 group-hover:translate-x-0'
                }`}
              >
                {label}
              </span>
              <span
                className={`block rounded-full transition-all duration-300 ${
                  isCurrent
                    ? 'h-2.5 w-2.5 bg-sky-300 shadow-[0_0_12px_rgba(125,211,252,0.8)]'
                    : 'h-1.5 w-1.5 bg-white/30 group-hover:bg-white/60'
                }`}
              />
            </button>
          );
        })}
      </aside>

      <div className="space-y-24 sm:space-y-32">
        {/* Chapter 0: Prologue / Hero */}
        <section
          ref={(el) => {
            sectionRefs.current[0] = el;
          }}
          data-about-chapter="0"
          data-chapter-active={activeChapter === 0 ? 'true' : 'false'}
          style={chapterStyle(0)}
          className="min-h-[54vh] flex flex-col justify-center liquid-glass rounded-[36px] p-7 sm:p-12 transition-[opacity,filter,transform] duration-200 ease-out"
        >
          <p className="text-xs font-mono-tabular uppercase tracking-[0.22em] text-sky-300/90">
            Ondine Audio · Studio Edition
          </p>
          <h1
            className="mt-4 font-display text-3xl sm:text-5xl font-semibold tracking-tight text-white leading-[1.12]"
            style={{ textWrap: 'balance' }}
          >
            Crafted for listeners who care how silence feels between every note.
          </h1>
          <p className="mt-5 text-sm sm:text-lg text-slate-300 leading-relaxed max-w-2xl">
            Ondine brings together liquid-glass acoustic design, real-time synced lyrics, and
            effortless group listening inside a calm, distraction-free atmosphere.
          </p>

          <div className="mt-8 flex items-center gap-3 text-xs text-slate-400">
            <span className="inline-flex h-8 w-8 items-center justify-center rounded-full liquid-glass-subtle text-sky-300">
              <ArrowDown className="h-4 w-4" aria-hidden="true" />
            </span>
            <span>Scroll slowly to bring each chapter into focus</span>
          </div>
        </section>

        {/* Chapter 1: The Architect — Lakshman Sharma */}
        <section
          ref={(el) => {
            sectionRefs.current[1] = el;
          }}
          data-about-chapter="1"
          data-chapter-active={activeChapter === 1 ? 'true' : 'false'}
          style={chapterStyle(1)}
          className="liquid-glass rounded-[36px] p-7 sm:p-12 transition-[opacity,filter,transform] duration-200 ease-out"
        >
          <p className="text-xs font-mono-tabular uppercase tracking-[0.22em] text-sky-300/90">
            01 · The Architect
          </p>

          <div className="mt-5 flex flex-col sm:flex-row sm:items-center gap-5">
            <div className="h-16 w-16 rounded-full liquid-glass-elevated flex items-center justify-center shrink-0 border border-white/25">
              <span className="font-display text-xl font-semibold text-white tracking-tight">
                LS
              </span>
            </div>
            <div>
              <h2 className="font-display text-2xl sm:text-4xl font-semibold tracking-tight text-white">
                Lakshman Sharma
              </h2>
              <p className="mt-1 text-sm sm:text-base text-sky-200/90 flex items-center gap-2">
                <Briefcase className="h-4 w-4 text-sky-300 shrink-0" aria-hidden="true" />
                <span>Senior Coding Expert · Enterprise Data Management</span>
              </p>
            </div>
          </div>

          <div className="mt-7 space-y-4 text-sm sm:text-base text-slate-300 leading-relaxed">
            <p>
              By day, Lakshman Sharma is a senior software engineering and data management
              specialist at a leading global multinational corporation — architecting resilient,
              high-throughput enterprise data ecosystems where precision, reliability, and clean
              abstractions are non-negotiable.
            </p>
            <p>
              Beyond corporate engineering, Lakshman created Ondine as an independent craft
              studio project driven by a simple conviction: everyday music listening deserves the
              same acoustic poise, visual restraint, and tactile polish found in flagship audio
              hardware.
            </p>
            <p className="text-slate-200/95">
              Every surface transition, lyric cadence, and subtle haptic pulse inside Ondine is
              personally directed and refined under his design standards.
            </p>
          </div>
        </section>

        {/* Chapter 2: Design Philosophy */}
        <section
          ref={(el) => {
            sectionRefs.current[2] = el;
          }}
          data-about-chapter="2"
          data-chapter-active={activeChapter === 2 ? 'true' : 'false'}
          style={chapterStyle(2)}
          className="liquid-glass rounded-[36px] p-7 sm:p-12 transition-[opacity,filter,transform] duration-200 ease-out"
        >
          <p className="text-xs font-mono-tabular uppercase tracking-[0.22em] text-sky-300/90">
            02 · Design Philosophy
          </p>
          <h2 className="mt-3 font-display text-2xl sm:text-4xl font-semibold tracking-tight text-white">
            Refracted glass. Quiet ergonomics. Zero clutter.
          </h2>

          <div className="mt-7 grid grid-cols-1 sm:grid-cols-2 gap-5">
            <div className="rounded-[26px] liquid-glass-subtle p-5 sm:p-6">
              <Layers className="h-5 w-5 text-sky-300" aria-hidden="true" />
              <h3 className="mt-3 font-display text-lg font-medium text-white">
                Optical Depth Over Noise
              </h3>
              <p className="mt-2 text-sm text-slate-300 leading-relaxed">
                Frosted translucent layers softly diffuse light from the active cover artwork so
                your focus stays effortlessly on the music rather than harsh chrome.
              </p>
            </div>

            <div className="rounded-[26px] liquid-glass-subtle p-5 sm:p-6">
              <Disc3 className="h-5 w-5 text-sky-300" aria-hidden="true" />
              <h3 className="mt-3 font-display text-lg font-medium text-white">
                Physical Acoustic Feel
              </h3>
              <p className="mt-2 text-sm text-slate-300 leading-relaxed">
                From capsule controls to calibrated vibration responses, each interaction feels
                deliberate, weighted, and comfortable during one-handed listening.
              </p>
            </div>
          </div>
        </section>

        {/* Chapter 3: Signature Capabilities (Experience-Only, Zero Implementation Secrets) */}
        <section
          ref={(el) => {
            sectionRefs.current[3] = el;
          }}
          data-about-chapter="3"
          data-chapter-active={activeChapter === 3 ? 'true' : 'false'}
          style={chapterStyle(3)}
          className="liquid-glass rounded-[36px] p-7 sm:p-12 transition-[opacity,filter,transform] duration-200 ease-out"
        >
          <p className="text-xs font-mono-tabular uppercase tracking-[0.22em] text-sky-300/90">
            03 · Signature Capabilities
          </p>
          <h2 className="mt-3 font-display text-2xl sm:text-4xl font-semibold tracking-tight text-white">
            Designed around how people actually listen.
          </h2>

          <div className="mt-7 space-y-4">
            {CAPABILITIES.map(({ icon: Icon, title, detail }) => (
              <div
                key={title}
                className="rounded-[24px] liquid-glass-subtle p-5 flex items-start gap-4"
              >
                <div className="h-10 w-10 rounded-full bg-white/[0.08] border border-white/15 flex items-center justify-center shrink-0 mt-0.5">
                  <Icon className="h-4.5 w-4.5 text-sky-300" aria-hidden="true" />
                </div>
                <div className="min-w-0">
                  <h3 className="font-display text-base sm:text-lg font-medium text-white">
                    {title}
                  </h3>
                  <p className="mt-1 text-sm text-slate-300 leading-relaxed">{detail}</p>
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Chapter 4: Built with Discipline */}
        <section
          ref={(el) => {
            sectionRefs.current[4] = el;
          }}
          data-about-chapter="4"
          data-chapter-active={activeChapter === 4 ? 'true' : 'false'}
          style={chapterStyle(4)}
          className="liquid-glass rounded-[36px] p-7 sm:p-12 transition-[opacity,filter,transform] duration-200 ease-out"
        >
          <p className="text-xs font-mono-tabular uppercase tracking-[0.22em] text-sky-300/90">
            04 · Built with Discipline
          </p>
          <h2 className="mt-3 font-display text-2xl sm:text-4xl font-semibold tracking-tight text-white">
            Respectful of your space, your groups, and your focus.
          </h2>

          <div className="mt-6 space-y-4 text-sm sm:text-base text-slate-300 leading-relaxed">
            <p className="flex items-start gap-3">
              <ShieldCheck className="h-5 w-5 text-emerald-300 shrink-0 mt-0.5" aria-hidden="true" />
              <span>
                <strong className="text-white font-medium">Privacy-First Listening:</strong>{' '}
                Designed for calm personal playback and respectful group sessions without noisy
                banners, intrusive popups, or unnecessary tracking.
              </span>
            </p>
            <p className="flex items-start gap-3">
              <Sparkles className="h-5 w-5 text-sky-300 shrink-0 mt-0.5" aria-hidden="true" />
              <span>
                <strong className="text-white font-medium">Continuously Refined:</strong> Every
                update focuses on smoother transitions, clearer acoustics, and enduring stability
                across devices.
              </span>
            </p>
          </div>
        </section>

        {/* Chapter 5: Copyright & Legal Notice */}
        <section
          ref={(el) => {
            sectionRefs.current[5] = el;
          }}
          data-about-chapter="5"
          data-chapter-active={activeChapter === 5 ? 'true' : 'false'}
          style={chapterStyle(5)}
          className="liquid-glass rounded-[36px] p-7 sm:p-12 transition-[opacity,filter,transform] duration-200 ease-out"
        >
          <div className="flex items-center gap-2.5 text-xs font-mono-tabular uppercase tracking-[0.22em] text-slate-300">
            <Scale className="h-4 w-4 text-sky-300" aria-hidden="true" />
            <span>05 · Copyright & Legal Disclaimer</span>
          </div>

          <h2 className="mt-4 font-display text-xl sm:text-2xl font-semibold text-white">
            © 2026 Lakshman Sharma · Ondine Audio. All Rights Reserved.
          </h2>

          <div className="mt-4 space-y-3 text-xs sm:text-sm text-slate-400 leading-relaxed">
            <p>
              The Ondine brand identity, interface layout, liquid-glass design language, visual
              composition, interaction choreography, and original software code are the exclusive
              intellectual property of Lakshman Sharma.
            </p>
            <p>
              Unauthorized copying, cloning, redistribution, reverse engineering, derivative
              repackaging, or commercial imitation of this application or its design system, in
              whole or in part, without prior written permission from the copyright holder is
              strictly prohibited.
            </p>
            <p>
              All third-party song titles, artist names, album artwork, audio streams, and lyric
              texts remain the sole property of their respective copyright owners and record
              labels. Ondine does not claim ownership of third-party musical works and provides a
              clean listening interface for personal enjoyment only.
            </p>
          </div>

          <div className="mt-8 pt-6 border-t border-white/10 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <p className="text-xs text-slate-400">
              Authored & directed by <span className="text-white font-medium">Lakshman Sharma</span>
            </p>
            <LiquidButton
              type="button"
              variant="primary"
              haptic="selection"
              onClick={onBack}
              className="h-11 min-h-[44px] px-6 rounded-full text-xs sm:text-sm font-medium self-start sm:self-auto"
            >
              Return to Listening
            </LiquidButton>
          </div>
        </section>
      </div>
    </div>
  );
}
