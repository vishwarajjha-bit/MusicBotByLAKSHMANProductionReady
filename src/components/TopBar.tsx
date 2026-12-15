import { motion } from 'motion/react';
import { Disc3, Search } from 'lucide-react';
import type { AppTab } from '../types/music';
import { LiquidButton } from './LiquidSurface';

interface TopBarProps {
  activeTab: AppTab;
  onSelectTab: (tab: AppTab) => void;
  isVcMode: boolean;
}

const NAV_ITEMS: { id: AppTab; label: string }[] = [
  { id: 'currents', label: 'Home' },
  { id: 'stage', label: 'Soundstage' },
  { id: 'eq', label: 'EQ' },
  { id: 'crate', label: 'Crate' },
  { id: 'wave', label: 'Lyrics' },
];

export function TopBar({ activeTab, onSelectTab, isVcMode }: TopBarProps) {
  const showOpenSearch = activeTab !== 'currents';

  return (
    <header className="sticky top-0 z-40 border-b border-white/12 bg-[#080b14]/72 backdrop-blur-2xl saturate-150">
      <div className="mx-auto flex h-12 md:h-16 max-w-7xl items-center justify-between gap-8 px-4 sm:px-6 lg:px-8">
        {/* Zone 1: Single-element Brand Wordmark */}
        <button
          type="button"
          onClick={() => onSelectTab(isVcMode ? 'stage' : 'currents')}
          className="font-display text-lg sm:text-xl font-semibold tracking-tight text-white whitespace-nowrap shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300/80 rounded-full px-2"
        >
          Ondine
        </button>

        {/* Zone 2: Desktop Single-Line Navigation Links with Frosted Capsule Active Indicator */}
        <nav
          aria-label="Primary navigation"
          className="hidden md:flex items-center gap-1.5 rounded-full liquid-glass-subtle p-1"
        >
          {NAV_ITEMS.map((item) => {
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectTab(item.id)}
                aria-current={isActive ? 'page' : undefined}
                className={`relative px-4 py-1.5 text-sm font-medium whitespace-nowrap shrink-0 cursor-pointer transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300/80 rounded-full ${
                  isActive ? 'text-white' : 'text-slate-300/80 hover:text-white'
                }`}
              >
                {isActive && (
                  <motion.span
                    layoutId="desktop-nav-indicator"
                    aria-hidden="true"
                    transition={{
                      type: 'spring',
                      stiffness: 420,
                      damping: 24,
                      mass: 0.85,
                    }}
                    className="absolute inset-0 rounded-full bg-white/[0.16] border border-white/20 shadow-[inset_0_1px_0_rgba(255,255,255,0.34)]"
                  />
                )}
                <span className="relative z-10">{item.label}</span>
              </button>
            );
          })}
        </nav>

        {/* Zone 3: Single Contextual Action (Capsule) */}
        <div className="flex items-center shrink-0">
          <LiquidButton
            type="button"
            variant="subtle"
            onClick={() => onSelectTab(showOpenSearch ? 'currents' : 'stage')}
            className="h-9 md:h-10 px-4 md:px-4.5 rounded-full text-xs sm:text-sm font-medium whitespace-nowrap shrink-0"
          >
            {showOpenSearch ? (
              <>
                <Search className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Search Music</span>
              </>
            ) : (
              <>
                <Disc3 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Now Playing</span>
              </>
            )}
          </LiquidButton>
        </div>
      </div>
    </header>
  );
}
