export interface QueueRowRect {
  top: number;
  height: number;
}

/**
 * Pure, immutable reorder helper: moves item from `fromIndex` to `toIndex`.
 * Returns the original array reference when indices are identical or invalid.
 */
export function reorderQueueItems<T>(
  items: readonly T[],
  fromIndex: number,
  toIndex: number
): T[] {
  const len = items.length;
  if (
    !Number.isInteger(fromIndex) ||
    !Number.isInteger(toIndex) ||
    fromIndex < 0 ||
    fromIndex >= len ||
    toIndex < 0 ||
    toIndex >= len ||
    fromIndex === toIndex
  ) {
    return [...items];
  }
  const next = [...items];
  const [moved] = next.splice(fromIndex, 1);
  next.splice(toIndex, 0, moved);
  return next;
}

/**
 * Computes the destination slot index for a dragged item given its live visual
 * center Y coordinate and the resting bounding boxes of all rows at drag start.
 */
export function computeDropTargetIndex(
  rects: readonly QueueRowRect[],
  fromIndex: number,
  draggedCenterY: number
): number {
  const len = rects.length;
  if (len <= 1 || fromIndex < 0 || fromIndex >= len) {
    return Math.max(0, Math.min(fromIndex, Math.max(0, len - 1)));
  }

  let target = fromIndex;
  if (draggedCenterY < rects[fromIndex].top + rects[fromIndex].height / 2) {
    for (let i = fromIndex - 1; i >= 0; i -= 1) {
      const mid = rects[i].top + rects[i].height / 2;
      if (draggedCenterY < mid) {
        target = i;
      } else {
        break;
      }
    }
  } else {
    for (let i = fromIndex + 1; i < len; i += 1) {
      const mid = rects[i].top + rects[i].height / 2;
      if (draggedCenterY > mid) {
        target = i;
      } else {
        break;
      }
    }
  }
  return target;
}

/**
 * Computes the vertical translation (px) for each non-dragged row so neighbors
 * glide smoothly out of the way to open the target drop slot.
 */
export function computeNeighborShiftPx(
  index: number,
  fromIndex: number,
  targetIndex: number,
  stepHeightPx: number
): number {
  if (index === fromIndex || fromIndex === targetIndex || stepHeightPx <= 0) {
    return 0;
  }
  if (fromIndex < targetIndex) {
    // Dragging downward: items between (fromIndex, targetIndex] slide UP
    if (index > fromIndex && index <= targetIndex) {
      return -stepHeightPx;
    }
    return 0;
  }
  // Dragging upward (e.g. last song -> 2nd position): items in [targetIndex, fromIndex) slide DOWN
  if (index >= targetIndex && index < fromIndex) {
    return stepHeightPx;
  }
  return 0;
}

/**
 * Computes the live preview 1-based queue position for each row while dragging.
 */
export function computePreviewPosition(
  index: number,
  fromIndex: number | null,
  targetIndex: number | null
): number {
  if (fromIndex === null || targetIndex === null || fromIndex === targetIndex) {
    return index + 1;
  }
  if (index === fromIndex) {
    return targetIndex + 1;
  }
  if (fromIndex < targetIndex) {
    if (index > fromIndex && index <= targetIndex) return index;
    return index + 1;
  }
  if (index >= targetIndex && index < fromIndex) return index + 2;
  return index + 1;
}
