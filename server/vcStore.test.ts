import test from 'node:test';
import assert from 'node:assert/strict';
import {
  applyVcControlAndEnqueue,
  drainPendingCommands,
  getGroupVcSession,
  upsertBotVcState,
  type VcTrackItem,
} from './vcStore';

function makeTrack(vidid: string, title: string, streamType: 'audio' | 'video' = 'audio'): VcTrackItem {
  return {
    vidid,
    title,
    artist: 'Test Artist',
    duration: 215,
    coverUrl: `https://i.ytimg.com/vi/${vidid}/hqdefault.jpg`,
    requestedBy: 'Listener',
    streamType,
  };
}

test('enqueue immediately appears in queue and survives stale bot heartbeat after drain', () => {
  const chatId = '-1009911001';
  const current = makeTrack('curr1111111', 'Current Playing Track');
  upsertBotVcState({
    chatId,
    groupTitle: 'Test VC Group',
    isPlaying: true,
    progress: 12,
    duration: 215,
    currentTrack: current,
    queue: [],
    source: 'bot',
  });

  const queued = makeTrack('next2222222', 'Queued Song Alpha');
  const { session } = applyVcControlAndEnqueue({
    chatId,
    action: 'enqueue',
    payload: { track: queued },
    issuedBy: 'Aarav',
  });

  assert.equal(session.queue.length, 1);
  assert.equal(session.queue[0].vidid, 'next2222222');
  assert.equal(session.queue[0].pending, true);
  assert.equal(session.queue[0].downloading, true);

  // Bot polls & drains command, then sends a routine heartbeat BEFORE finishing put_queue
  drainPendingCommands();
  const afterStaleHeartbeat = upsertBotVcState({
    chatId,
    isPlaying: true,
    progress: 16,
    duration: 215,
    currentTrack: current,
    queue: [],
    source: 'bot',
  });

  // Track must STAY visible in queue instead of vanishing!
  assert.equal(afterStaleHeartbeat.queue.length, 1);
  assert.equal(afterStaleHeartbeat.queue[0].vidid, 'next2222222');
  assert.equal(afterStaleHeartbeat.queue[0].pending, true);

  // Once bot confirms the track (in pre-downloaded state), pending merges cleanly without duplicate
  const afterBotPreDownload = upsertBotVcState({
    chatId,
    isPlaying: true,
    progress: 18,
    duration: 215,
    currentTrack: current,
    queue: [{ ...queued, downloading: true }],
    source: 'bot',
  });

  assert.equal(afterBotPreDownload.queue.length, 1);
  assert.equal(afterBotPreDownload.queue[0].vidid, 'next2222222');
  assert.equal(afterBotPreDownload.queue[0].downloading, true);
  assert.equal(afterBotPreDownload.queue[0].pending, undefined);

  // Once bot finishes background pre-download, downloading flips to false
  const afterBotDownloaded = upsertBotVcState({
    chatId,
    isPlaying: true,
    progress: 24,
    duration: 215,
    currentTrack: current,
    queue: [{ ...queued, downloading: false }],
    source: 'bot',
  });

  assert.equal(afterBotDownloaded.queue.length, 1);
  assert.equal(afterBotDownloaded.queue[0].downloading, false);
});

test('play_next places track at front and remove_queue / stop prune pending entries', () => {
  const chatId = '-1009911002';
  const current = makeTrack('curr3333333', 'Active Track');
  const existingQ = makeTrack('oldq4444444', 'Existing Queued Track');

  upsertBotVcState({
    chatId,
    groupTitle: 'Priority Test Group',
    isPlaying: true,
    currentTrack: current,
    queue: [existingQ],
    source: 'bot',
  });

  const urgent = makeTrack('urgt5555555', 'Play Next Video', 'video');
  applyVcControlAndEnqueue({
    chatId,
    action: 'play_next',
    payload: { track: urgent },
    issuedBy: 'Admin',
  });

  drainPendingCommands();
  const afterHeartbeat = upsertBotVcState({
    chatId,
    isPlaying: true,
    currentTrack: current,
    queue: [existingQ],
    source: 'bot',
  });
  assert.equal(afterHeartbeat.queue.length, 2);
  assert.equal(afterHeartbeat.queue[0].vidid, 'urgt5555555');
  assert.equal(afterHeartbeat.queue[1].vidid, 'oldq4444444');

  // Removing the pending track prunes it so subsequent heartbeats don't resurrect it
  applyVcControlAndEnqueue({
    chatId,
    action: 'remove_queue',
    payload: { index: 0, vidid: 'urgt5555555' },
    issuedBy: 'Admin',
  });
  drainPendingCommands();
  const afterRemoveHeartbeat = upsertBotVcState({
    chatId,
    isPlaying: true,
    currentTrack: current,
    queue: [existingQ],
    source: 'bot',
  });
  assert.equal(afterRemoveHeartbeat.queue.length, 1);
  assert.equal(afterRemoveHeartbeat.queue[0].vidid, 'oldq4444444');

  // Stopping clears everything
  applyVcControlAndEnqueue({
    chatId,
    action: 'stop',
    issuedBy: 'Admin',
  });
  const stopped = getGroupVcSession(chatId);
  assert.equal(stopped?.currentTrack, null);
  assert.equal(stopped?.queue.length, 0);
});
