import assert from 'node:assert/strict';
import test from 'node:test';
import {
  computeDropTargetIndex,
  computeNeighborShiftPx,
  computePreviewPosition,
  reorderQueueItems,
} from './queueReorder';

test('reorderQueueItems moves last song to second position cleanly', () => {
  const list = ['Song A', 'Song B', 'Song C', 'Song D', 'Song E'];
  const reordered = reorderQueueItems(list, 4, 1);
  assert.deepEqual(reordered, ['Song A', 'Song E', 'Song B', 'Song C', 'Song D']);
  // Original array must remain untouched
  assert.deepEqual(list, ['Song A', 'Song B', 'Song C', 'Song D', 'Song E']);
});

test('reorderQueueItems moves first song to last position cleanly', () => {
  const list = ['A', 'B', 'C', 'D'];
  assert.deepEqual(reorderQueueItems(list, 0, 3), ['B', 'C', 'D', 'A']);
});

test('reorderQueueItems returns shallow copy on invalid or equal indices', () => {
  const list = ['A', 'B', 'C'];
  assert.deepEqual(reorderQueueItems(list, 1, 1), ['A', 'B', 'C']);
  assert.deepEqual(reorderQueueItems(list, -1, 2), ['A', 'B', 'C']);
  assert.deepEqual(reorderQueueItems(list, 0, 99), ['A', 'B', 'C']);
  assert.deepEqual(reorderQueueItems(list, 0.5, 2), ['A', 'B', 'C']);
});

test('computeDropTargetIndex tracks upward drag from last item to 2nd position', () => {
  // 4 rows, each 64px tall with 6px gap => tops at 0, 70, 140, 210
  const rects = [
    { top: 0, height: 64 },
    { top: 70, height: 64 },
    { top: 140, height: 64 },
    { top: 210, height: 64 },
  ];

  // Resting center of last item (index 3) is 242 -> target stays 3
  assert.equal(computeDropTargetIndex(rects, 3, 242), 3);
  // Dragged above index 2 midpoint (172) -> target becomes 2
  assert.equal(computeDropTargetIndex(rects, 3, 160), 2);
  // Dragged above index 1 midpoint (102) -> target becomes 1 (2nd position!)
  assert.equal(computeDropTargetIndex(rects, 3, 95), 1);
  // Dragged above index 0 midpoint (32) -> target becomes 0 (1st position)
  assert.equal(computeDropTargetIndex(rects, 3, 20), 0);
});

test('computeDropTargetIndex tracks downward drag from 1st item to 3rd position', () => {
  const rects = [
    { top: 0, height: 64 },
    { top: 70, height: 64 },
    { top: 140, height: 64 },
    { top: 210, height: 64 },
  ];

  assert.equal(computeDropTargetIndex(rects, 0, 32), 0);
  assert.equal(computeDropTargetIndex(rects, 0, 110), 1);
  assert.equal(computeDropTargetIndex(rects, 0, 180), 2);
  assert.equal(computeDropTargetIndex(rects, 0, 260), 3);
});

test('computeNeighborShiftPx shifts intermediate items cleanly during upward & downward drags', () => {
  // Moving index 3 -> index 1 (last -> 2nd): indices 1 and 2 shift DOWN (+70px), index 0 stays 0
  assert.equal(computeNeighborShiftPx(0, 3, 1, 70), 0);
  assert.equal(computeNeighborShiftPx(1, 3, 1, 70), 70);
  assert.equal(computeNeighborShiftPx(2, 3, 1, 70), 70);
  assert.equal(computeNeighborShiftPx(3, 3, 1, 70), 0);

  // Moving index 0 -> index 2: indices 1 and 2 shift UP (-70px), index 3 stays 0
  assert.equal(computeNeighborShiftPx(0, 0, 2, 70), 0);
  assert.equal(computeNeighborShiftPx(1, 0, 2, 70), -70);
  assert.equal(computeNeighborShiftPx(2, 0, 2, 70), -70);
  assert.equal(computeNeighborShiftPx(3, 0, 2, 70), 0);
});

test('computePreviewPosition reflects live 1-based queue numbers during drag', () => {
  // Dragging #4 (index 3) to #2 (index 1)
  assert.equal(computePreviewPosition(0, 3, 1), 1);
  assert.equal(computePreviewPosition(1, 3, 1), 3);
  assert.equal(computePreviewPosition(2, 3, 1), 4);
  assert.equal(computePreviewPosition(3, 3, 1), 2);
});
