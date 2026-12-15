import { GripVertical, Loader2, Video, X } from 'lucide-react';
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
} from 'react';
import {
  computeDropTargetIndex,
  computeNeighborShiftPx,
  computePreviewPosition,
  type QueueRowRect,
} from '../utils/queueReorder';
import { triggerTelegramHaptic } from '../utils/telegramBridge';
import { emitWaterWave } from './WaterWaveCanvas';

export interface QueueDisplayItem {
  key: string;
  title: string;
  subtitle: string;
  statusLine?: string;
  coverUrl: string;
  isHighlighted?: boolean;
  isCurrent?: boolean;
  isVideo?: boolean;
  isMine?: boolean;
  isPreparing?: boolean;
  indexLabelPrefix?: '#' | '';
  padIndex?: boolean;
}

interface DraggableQueueListProps {
  items: QueueDisplayItem[];
  canReorder: boolean;
  canSelect: boolean;
  canRemove: boolean;
  maxHeightClass?: string;
  listTestId?: string;
  onSelectItem: (index: number) => void;
  onRemoveItem: (index: number) => void;
  onReorder: (fromIndex: number, toIndex: number) => void;
}

interface ActiveDragState {
  pointerId: number;
  fromIndex: number;
  targetIndex: number;
  offsetY: number;
  stepHeight: number;
  startClientY: number;
  startScrollTop: number;
  startItemCenterY: number;
  rects: QueueRowRect[];
}

const TOUCH_HOLD_MS = 175;
const MOUSE_HOLD_MS = 125;
const SCROLL_CANCEL_PX = 8;
const MOUSE_DRAG_PX = 6;

export function DraggableQueueList({
  items,
  canReorder,
  canSelect,
  canRemove,
  maxHeightClass = 'max-h-[400px]',
  listTestId = 'queue-list',
  onSelectItem,
  onRemoveItem,
  onReorder,
}: DraggableQueueListProps) {
  const listRef = useRef<HTMLUListElement | null>(null);
  const rowRefs = useRef<Array<HTMLLIElement | null>>([]);
  const [drag, setDrag] = useState<ActiveDragState | null>(null);
  const [holdingIndex, setHoldingIndex] = useState<number | null>(null);
  const [settledKey, setSettledKey] = useState<string | null>(null);

  const dragRef = useRef<ActiveDragState | null>(null);
  dragRef.current = drag;

  const pendingRef = useRef<{
    pointerId: number;
    pointerType: string;
    index: number;
    startX: number;
    startY: number;
    lastY: number;
    timerId: number | null;
    targetEl: HTMLElement | null;
  } | null>(null);

  const suppressClickUntilRef = useRef<number>(0);
  const autoScrollRafRef = useRef<number | null>(null);
  const latestClientYRef = useRef<number>(0);
  const settledTimerRef = useRef<number | null>(null);

  const allowDrag = canReorder && items.length > 1;

  const clearPending = useCallback(() => {
    const p = pendingRef.current;
    if (p?.timerId !== null && p?.timerId !== undefined) {
      window.clearTimeout(p.timerId);
    }
    pendingRef.current = null;
    setHoldingIndex(null);
  }, []);

  const stopAutoScroll = useCallback(() => {
    if (autoScrollRafRef.current !== null) {
      window.cancelAnimationFrame(autoScrollRafRef.current);
      autoScrollRafRef.current = null;
    }
  }, []);

  const activateDrag = useCallback(
    (index: number, pointerId: number, clientX: number, clientY: number, captureEl: HTMLElement | null) => {
      const list = listRef.current;
      if (!list) return;

      const listScrollTop = list.scrollTop;
      const rects: QueueRowRect[] = items.map((_, i) => {
        const el = rowRefs.current[i];
        if (!el) return { top: i * 68, height: 62 };
        const r = el.getBoundingClientRect();
        return { top: r.top + listScrollTop, height: r.height };
      });

      const fromRect = rects[index];
      if (!fromRect) return;

      let stepHeight = fromRect.height + 6;
      if (index + 1 < rects.length) {
        stepHeight = Math.max(40, rects[index + 1].top - fromRect.top);
      } else if (index > 0) {
        stepHeight = Math.max(40, fromRect.top - rects[index - 1].top);
      }

      try {
        captureEl?.setPointerCapture(pointerId);
      } catch {
        // Ignore if element does not support capture on this pointer
      }

      latestClientYRef.current = clientY;
      const nextDrag: ActiveDragState = {
        pointerId,
        fromIndex: index,
        targetIndex: index,
        offsetY: 0,
        stepHeight,
        startClientY: clientY,
        startScrollTop: listScrollTop,
        startItemCenterY: fromRect.top + fromRect.height / 2,
        rects,
      };
      dragRef.current = nextDrag;
      setDrag(nextDrag);
      setHoldingIndex(null);
      suppressClickUntilRef.current = Date.now() + 450;

      triggerTelegramHaptic('medium');
      emitWaterWave(clientX, clientY, {
        intensity: 0.8,
        maxRadius: 135,
        duration: 540,
      });
    },
    [items]
  );

  const updateDragPosition = useCallback((clientY: number) => {
    const active = dragRef.current;
    const list = listRef.current;
    if (!active || !list) return;

    latestClientYRef.current = clientY;
    const scrollDelta = list.scrollTop - active.startScrollTop;
    const rawOffsetY = clientY - active.startClientY + scrollDelta;

    const firstRect = active.rects[0];
    const lastRect = active.rects[active.rects.length - 1];
    const fromRect = active.rects[active.fromIndex];
    const minOffset = firstRect ? firstRect.top - fromRect.top - 14 : -300;
    const maxOffset = lastRect ? lastRect.top - fromRect.top + 14 : 300;
    const clampedOffsetY = Math.max(minOffset, Math.min(maxOffset, rawOffsetY));

    const draggedCenterY = active.startItemCenterY + clampedOffsetY;
    const nextTarget = computeDropTargetIndex(active.rects, active.fromIndex, draggedCenterY);

    if (nextTarget !== active.targetIndex) {
      triggerTelegramHaptic('selection');
    }

    const updated: ActiveDragState = {
      ...active,
      offsetY: clampedOffsetY,
      targetIndex: nextTarget,
    };
    dragRef.current = updated;
    setDrag(updated);
  }, []);

  const finishDrag = useCallback(
    (commit: boolean, releaseX?: number, releaseY?: number) => {
      stopAutoScroll();
      const active = dragRef.current;
      dragRef.current = null;
      setDrag(null);
      clearPending();
      suppressClickUntilRef.current = Date.now() + 350;

      if (!active) return;

      if (commit && active.fromIndex !== active.targetIndex) {
        const movedItem = items[active.fromIndex];
        onReorder(active.fromIndex, active.targetIndex);
        triggerTelegramHaptic('light');
        if (typeof releaseX === 'number' && typeof releaseY === 'number') {
          emitWaterWave(releaseX, releaseY, {
            intensity: 0.65,
            maxRadius: 110,
            duration: 460,
          });
        }
        if (movedItem) {
          setSettledKey(movedItem.key);
          if (settledTimerRef.current !== null) {
            window.clearTimeout(settledTimerRef.current);
          }
          settledTimerRef.current = window.setTimeout(() => {
            setSettledKey(null);
          }, 360);
        }
      }
    },
    [clearPending, items, onReorder, stopAutoScroll]
  );

  // Global listeners while holding or dragging so releasing outside the list always settles cleanly
  useEffect(() => {
    const handlePointerMove = (e: PointerEvent) => {
      const active = dragRef.current;
      if (active) {
        if (e.pointerId !== active.pointerId) return;
        e.preventDefault();
        updateDragPosition(e.clientY);

        // Gentle auto-scroll inside scrollable queue container when near top/bottom edge
        const list = listRef.current;
        if (list && list.scrollHeight > list.clientHeight + 4) {
          const rect = list.getBoundingClientRect();
          const edgeZone = 44;
          const distTop = e.clientY - rect.top;
          const distBottom = rect.bottom - e.clientY;
          const needsScroll = distTop < edgeZone || distBottom < edgeZone;

          if (needsScroll && autoScrollRafRef.current === null) {
            const step = () => {
              const cur = dragRef.current;
              const container = listRef.current;
              if (!cur || !container) {
                autoScrollRafRef.current = null;
                return;
              }
              const r = container.getBoundingClientRect();
              const y = latestClientYRef.current;
              let delta = 0;
              if (y - r.top < edgeZone) {
                delta = -Math.max(2, ((edgeZone - (y - r.top)) / edgeZone) * 9);
              } else if (r.bottom - y < edgeZone) {
                delta = Math.max(2, ((edgeZone - (r.bottom - y)) / edgeZone) * 9);
              }
              if (delta !== 0) {
                const prevTop = container.scrollTop;
                container.scrollTop += delta;
                if (container.scrollTop !== prevTop) {
                  updateDragPosition(y);
                }
                autoScrollRafRef.current = window.requestAnimationFrame(step);
              } else {
                autoScrollRafRef.current = null;
              }
            };
            autoScrollRafRef.current = window.requestAnimationFrame(step);
          }
        }
        return;
      }

      const pending = pendingRef.current;
      if (!pending || e.pointerId !== pending.pointerId) return;
      pending.lastY = e.clientY;
      const dx = Math.abs(e.clientX - pending.startX);
      const dy = Math.abs(e.clientY - pending.startY);

      if (pending.pointerType === 'touch') {
        if (dx > SCROLL_CANCEL_PX || dy > SCROLL_CANCEL_PX) {
          clearPending();
        }
      } else if (dy > MOUSE_DRAG_PX) {
        // Mouse press + vertical drag starts smoothly even before hold timeout completes
        const idx = pending.index;
        const pid = pending.pointerId;
        const el = pending.targetEl;
        clearPending();
        activateDrag(idx, pid, e.clientX, e.clientY, el);
      }
    };

    const handlePointerUp = (e: PointerEvent) => {
      if (dragRef.current && e.pointerId === dragRef.current.pointerId) {
        finishDrag(true, e.clientX, e.clientY);
        return;
      }
      if (pendingRef.current && e.pointerId === pendingRef.current.pointerId) {
        clearPending();
      }
    };

    const handlePointerCancel = (e: PointerEvent) => {
      if (dragRef.current && e.pointerId === dragRef.current.pointerId) {
        finishDrag(false);
        return;
      }
      if (pendingRef.current && e.pointerId === pendingRef.current.pointerId) {
        clearPending();
      }
    };

    // Block native WebView touch scroll strictly while an item is actively being dragged
    const handleTouchMove = (e: TouchEvent) => {
      if (dragRef.current) {
        e.preventDefault();
      }
    };

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && dragRef.current) {
        finishDrag(false);
      }
    };

    window.addEventListener('pointermove', handlePointerMove, { passive: false });
    window.addEventListener('pointerup', handlePointerUp);
    window.addEventListener('pointercancel', handlePointerCancel);
    window.addEventListener('touchmove', handleTouchMove, { passive: false });
    window.addEventListener('keydown', handleKeyDown);

    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', handlePointerUp);
      window.removeEventListener('pointercancel', handlePointerCancel);
      window.removeEventListener('touchmove', handleTouchMove);
      window.removeEventListener('keydown', handleKeyDown);
      stopAutoScroll();
    };
  }, [activateDrag, clearPending, finishDrag, stopAutoScroll, updateDragPosition]);

  useEffect(() => {
    return () => {
      if (settledTimerRef.current !== null) {
        window.clearTimeout(settledTimerRef.current);
      }
      clearPending();
    };
  }, [clearPending]);

  const handleRowPointerDown = (
    e: ReactPointerEvent<HTMLDivElement>,
    index: number,
    immediate: boolean
  ) => {
    if (!allowDrag) return;
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    const target = e.target as HTMLElement | null;
    if (target?.closest('[data-queue-remove="true"]')) {
      return;
    }

    const pointerId = e.pointerId;
    const pointerType = e.pointerType;
    const startX = e.clientX;
    const startY = e.clientY;
    const captureEl = e.currentTarget;

    if (immediate) {
      e.preventDefault();
      e.stopPropagation();
      activateDrag(index, pointerId, startX, startY, captureEl);
      return;
    }

    clearPending();
    setHoldingIndex(index);
    const delay = pointerType === 'touch' ? TOUCH_HOLD_MS : MOUSE_HOLD_MS;
    const timerId = window.setTimeout(() => {
      const currentPending = pendingRef.current;
      if (!currentPending || currentPending.pointerId !== pointerId) return;
      clearPending();
      activateDrag(index, pointerId, startX, currentPending.lastY, captureEl);
    }, delay);

    pendingRef.current = {
      pointerId,
      pointerType,
      index,
      startX,
      startY,
      lastY: startY,
      timerId,
      targetEl: captureEl,
    };
  };

  const isDragging = drag !== null;

  return (
    <div className="space-y-2">
      {allowDrag && (
        <div className="flex items-center justify-between px-1 text-[11px] text-slate-400">
          <span className="flex items-center gap-1.5">
            <GripVertical className="h-3.5 w-3.5 text-sky-300/75" aria-hidden="true" />
            <span>
              {isDragging
                ? `Moving #${drag.fromIndex + 1} → #${drag.targetIndex + 1}`
                : 'Hold & drag any track to reorder'}
            </span>
          </span>
          {isDragging && (
            <span className="font-mono-tabular text-sky-300 font-medium">Release to drop</span>
          )}
        </div>
      )}

      <ul
        ref={listRef}
        data-testid={listTestId}
        data-dragging={isDragging ? 'true' : 'false'}
        className={`relative space-y-1.5 ${maxHeightClass} overflow-y-auto overflow-x-hidden px-2.5 -mx-2.5 py-2 ${
          isDragging ? 'select-none' : ''
        }`}
      >
        {items.map((item, idx) => {
          const isThisDragged = drag?.fromIndex === idx;
          const isOtherFloating = isDragging && !isThisDragged;
          const isPressHolding = !isDragging && holdingIndex === idx;
          const isJustSettled = !isDragging && settledKey === item.key;

          const shiftPx = drag
            ? computeNeighborShiftPx(idx, drag.fromIndex, drag.targetIndex, drag.stepHeight)
            : 0;

          const previewNum = computePreviewPosition(
            idx,
            drag ? drag.fromIndex : null,
            drag ? drag.targetIndex : null
          );

          const formattedIndex = item.padIndex
            ? String(previewNum).padStart(2, '0')
            : `${item.indexLabelPrefix ?? '#'}${previewNum}`;

          const wrapperStyle: CSSProperties = isThisDragged
            ? {
                transform: `translate3d(0, ${drag.offsetY}px, 0)`,
                zIndex: 30,
                position: 'relative',
              }
            : isDragging
              ? {
                  transform: `translate3d(0, ${shiftPx}px, 0)`,
                  zIndex: 10,
                  position: 'relative',
                }
              : {
                  position: 'relative',
                };

          const floatStyle: CSSProperties | undefined = isOtherFloating
            ? ({
                '--float-delay': `${(idx % 6) * 140}ms`,
              } as CSSProperties)
            : undefined;

          return (
            <li
              key={item.key}
              ref={(el) => {
                rowRefs.current[idx] = el;
              }}
              data-queue-item-index={idx}
              data-dragging-item={isThisDragged ? 'true' : 'false'}
              data-floating-neighbor={isOtherFloating ? 'true' : 'false'}
              style={wrapperStyle}
              className={isDragging && !isThisDragged ? 'queue-slot-transition' : undefined}
            >
              <div
                onPointerDown={(e) => handleRowPointerDown(e, idx, false)}
                onContextMenu={(e) => {
                  if (allowDrag) e.preventDefault();
                }}
                style={floatStyle}
                className={`glass-row flex items-center gap-2 sm:gap-2.5 rounded-[22px] p-2 ${
                  allowDrag ? 'select-none' : ''
                } ${
                  isThisDragged
                    ? 'queue-bubble-card cursor-grabbing'
                    : isOtherFloating
                      ? 'queue-neighbor-floating'
                      : isPressHolding
                        ? 'scale-[0.985] border-sky-300/40 bg-sky-400/[0.09]'
                        : isJustSettled
                          ? 'queue-bubble-settle border-sky-300/45 bg-sky-400/[0.08]'
                          : item.isCurrent
                            ? 'bg-white/[0.11] border-white/25'
                            : item.isMine
                              ? 'border-sky-300/40 bg-sky-400/[0.08]'
                              : ''
                }`}
              >
                {allowDrag && (
                  <div
                    role="button"
                    tabIndex={0}
                    data-drag-handle="true"
                    aria-label={`Drag to reorder ${item.title}`}
                    onPointerDown={(e) => handleRowPointerDown(e, idx, true)}
                    onClick={(e) => e.stopPropagation()}
                    onKeyDown={(e) => {
                      if (e.key === 'ArrowUp' && idx > 0) {
                        e.preventDefault();
                        onReorder(idx, idx - 1);
                      } else if (e.key === 'ArrowDown' && idx < items.length - 1) {
                        e.preventDefault();
                        onReorder(idx, idx + 1);
                      }
                    }}
                    className={`touch-none min-h-[40px] w-7 flex items-center justify-center rounded-xl shrink-0 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 ${
                      isThisDragged
                        ? 'text-sky-200 cursor-grabbing'
                        : 'text-slate-400/80 hover:text-sky-200 hover:bg-white/[0.07] cursor-grab'
                    }`}
                  >
                    <GripVertical className="h-4 w-4" aria-hidden="true" />
                  </div>
                )}

                <span
                  className={`w-6 text-center text-xs font-mono-tabular shrink-0 transition-colors ${
                    isThisDragged
                      ? 'text-sky-200 font-semibold'
                      : 'text-slate-400'
                  }`}
                >
                  {formattedIndex}
                </span>

                <button
                  type="button"
                  disabled={!canSelect}
                  onClick={(e) => {
                    if (Date.now() < suppressClickUntilRef.current || dragRef.current) {
                      e.preventDefault();
                      e.stopPropagation();
                      return;
                    }
                    onSelectItem(idx);
                  }}
                  aria-label={`Play ${item.title}`}
                  className={`flex flex-1 min-w-0 items-center gap-2.5 sm:gap-3 text-left rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-300 ${
                    isThisDragged
                      ? 'cursor-grabbing'
                      : canSelect
                        ? 'cursor-pointer'
                        : 'cursor-default'
                  }`}
                >
                  <div className="h-10 w-10 shrink-0 overflow-hidden rounded-[14px] border border-white/15 bg-slate-900">
                    <img
                      src={item.coverUrl}
                      alt=""
                      draggable={false}
                      referrerPolicy="no-referrer"
                      className="h-full w-full object-cover pointer-events-none"
                    />
                  </div>
                  <div className="min-w-0 flex-1">
                    <p
                      className={`text-sm font-medium truncate ${
                        item.isCurrent || isThisDragged ? 'text-sky-200' : 'text-white'
                      }`}
                    >
                      {item.title}
                    </p>
                    <p className="text-xs text-slate-400 truncate">{item.subtitle}</p>
                    {item.statusLine && (
                      <p
                        className={`text-[11px] font-mono-tabular mt-0.5 flex items-center gap-1 ${
                          item.isMine || item.isPreparing
                            ? 'text-sky-300 font-medium'
                            : item.isVideo
                              ? 'text-sky-200/90'
                              : 'text-slate-400/80'
                        }`}
                      >
                        {item.isPreparing && (
                          <Loader2 className="h-3 w-3 shrink-0 animate-spin" aria-hidden="true" />
                        )}
                        {item.isVideo && <Video className="h-3 w-3 shrink-0" aria-hidden="true" />}
                        <span className="truncate">{item.statusLine}</span>
                      </p>
                    )}
                  </div>
                </button>

                {canRemove && (
                  <button
                    type="button"
                    data-queue-remove="true"
                    data-testid={`queue-remove-${idx}`}
                    onPointerDown={(e) => {
                      e.stopPropagation();
                    }}
                    onTouchStart={(e) => {
                      e.stopPropagation();
                    }}
                    onClick={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      triggerTelegramHaptic('light');
                      onRemoveItem(idx);
                    }}
                    aria-label={`Remove ${item.title} from queue`}
                    className="relative z-20 touch-manipulation select-none min-h-[44px] min-w-[44px] flex items-center justify-center rounded-full bg-white/[0.06] text-slate-300 hover:text-rose-200 hover:bg-rose-500/20 active:bg-rose-500/35 active:scale-90 transition-all cursor-pointer shrink-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-300/80"
                  >
                    <X className="h-4 w-4 pointer-events-none" aria-hidden="true" />
                  </button>
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
