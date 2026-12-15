import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildMediaMetadataPayload,
  registerMediaSessionHandlers,
  syncMediaSessionMetadata,
  syncMediaSessionPlaybackState,
  syncMediaSessionPosition,
  type MediaSessionLike,
} from './mediaSession';

function createMockMediaSession() {
  const actions = new Map<string, ((details?: { seekTime?: number; seekOffset?: number }) => void) | null>();
  let lastPosition: { duration?: number; playbackRate?: number; position?: number } | undefined;

  const session: MediaSessionLike = {
    metadata: null,
    playbackState: 'none',
    setActionHandler(action, handler) {
      actions.set(action, handler);
    },
    setPositionState(state) {
      lastPosition = state;
    },
  };

  return {
    session,
    actions,
    getLastPosition: () => lastPosition,
  };
}

test('buildMediaMetadataPayload creates multi-size artwork only for valid http/https cover URLs', () => {
  const withCover = buildMediaMetadataPayload({
    title: 'Kesariya',
    artist: 'Arijit Singh',
    album: 'Brahmastra',
    coverUrl: 'https://i.ytimg.com/vi/BddP6PYo2gs/hqdefault.jpg',
  });
  assert.equal(withCover.title, 'Kesariya');
  assert.equal(withCover.artist, 'Arijit Singh');
  assert.equal(withCover.album, 'Brahmastra');
  assert.equal(withCover.artwork.length, 3);

  const withoutCover = buildMediaMetadataPayload({
    title: 'Local Track',
    artist: 'Unknown',
    coverUrl: 'javascript:alert(1)',
  });
  assert.equal(withoutCover.artwork.length, 0);
});

test('syncMediaSessionMetadata, playbackState, and position clamp values cleanly', () => {
  const { session, getLastPosition } = createMockMediaSession();

  assert.equal(
    syncMediaSessionMetadata(
      {
        title: 'Tum Hi Ho',
        artist: 'Arijit Singh',
        coverUrl: 'https://i.ytimg.com/vi/Umqb9KENgmk/hqdefault.jpg',
      },
      session
    ),
    true
  );
  assert.ok(session.metadata);

  assert.equal(syncMediaSessionPlaybackState('playing', session), true);
  assert.equal(session.playbackState, 'playing');

  assert.equal(
    syncMediaSessionPosition({ duration: 240, position: 310, playbackRate: 1 }, session),
    true
  );
  assert.deepEqual(getLastPosition(), { duration: 240, position: 240, playbackRate: 1 });

  // Zero duration is safely skipped
  assert.equal(syncMediaSessionPosition({ duration: 0, position: 10 }, session), false);

  // Clearing metadata works
  assert.equal(syncMediaSessionMetadata(null, session), true);
  assert.equal(session.metadata, null);
});

test('registerMediaSessionHandlers wires lock-screen actions and clears them on cleanup', () => {
  const { session, actions } = createMockMediaSession();
  const events: string[] = [];

  const cleanup = registerMediaSessionHandlers(
    {
      onPlay: () => events.push('play'),
      onPause: () => events.push('pause'),
      onPrev: () => events.push('prev'),
      onNext: () => events.push('next'),
      onSeekTo: (s) => events.push(`seek:${s}`),
      onSeekBackward: (o) => events.push(`back:${o}`),
      onSeekForward: (o) => events.push(`fwd:${o}`),
    },
    session
  );

  actions.get('play')?.();
  actions.get('pause')?.();
  actions.get('previoustrack')?.();
  actions.get('nexttrack')?.();
  actions.get('seekto')?.({ seekTime: 42 });
  actions.get('seekbackward')?.({ seekOffset: 15 });
  actions.get('seekforward')?.({});

  assert.deepEqual(events, ['play', 'pause', 'prev', 'next', 'seek:42', 'back:15', 'fwd:10']);

  cleanup();
  assert.equal(actions.get('play'), null);
  assert.equal(actions.get('pause'), null);
  assert.equal(actions.get('nexttrack'), null);

  // Gracefully degrades when session is null
  assert.equal(syncMediaSessionPlaybackState('playing', null), false);
  const noopCleanup = registerMediaSessionHandlers({}, null);
  assert.doesNotThrow(() => noopCleanup());
});
