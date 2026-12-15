import crypto from 'node:crypto';
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  buildSafeTrackSlug,
  getConfiguredApiUrl,
  getConfiguredMirrors,
  hasTelegramVcManageRight,
  isAllowedExternalBaseUrl,
  isTelegramChatAdmin,
  parseStartParam,
  verifyTelegramInitData,
} from './telegramAuth';

function signTestInitData(fields: Record<string, string>, botToken: string): string {
  const params = new URLSearchParams(fields);
  const pairs: string[] = [];
  params.forEach((v, k) => pairs.push(`${k}=${v}`));
  pairs.sort((a, b) => a.localeCompare(b));
  const checkString = pairs.join('\n');
  const secretKey = crypto.createHmac('sha256', 'WebAppData').update(botToken).digest();
  const hash = crypto.createHmac('sha256', secretKey).update(checkString).digest('hex');
  params.set('hash', hash);
  return params.toString();
}

test('parseStartParam extracts group chatId for vc_ and vcsearch_ deep links', () => {
  assert.deepEqual(parseStartParam('vc_-1001982736451'), {
    mode: 'vc',
    chatId: '-1001982736451',
    initialTab: 'stage',
  });
  assert.deepEqual(parseStartParam('vcsearch_-1001982736451'), {
    mode: 'vc',
    chatId: '-1001982736451',
    initialTab: 'search',
  });
  assert.deepEqual(parseStartParam('personal'), {
    mode: 'personal',
    chatId: null,
  });
  assert.deepEqual(parseStartParam(null), {
    mode: 'personal',
    chatId: null,
  });
});

test('verifyTelegramInitData validates authentic HMAC and rejects tampering or expiry', () => {
  const token = '123456:TEST_BOT_TOKEN_FOR_UNIT_TESTS';
  const nowSec = Math.floor(Date.now() / 1000);
  const validInit = signTestInitData(
    {
      auth_date: String(nowSec),
      start_param: 'vc_-100123456',
      user: JSON.stringify({ id: 987654, first_name: 'Ritesh', username: 'ritesh_admin' }),
    },
    token
  );

  const ok = verifyTelegramInitData(validInit, token);
  assert.equal(ok.valid, true);
  assert.equal(ok.user?.id, 987654);
  assert.equal(ok.startParam, 'vc_-100123456');

  const tampered = validInit.replace('987654', '111111');
  assert.equal(verifyTelegramInitData(tampered, token).valid, false);

  const expired = signTestInitData(
    {
      auth_date: String(nowSec - 100000),
      user: JSON.stringify({ id: 987654 }),
    },
    token
  );
  assert.equal(verifyTelegramInitData(expired, token).valid, false);
});

test('isTelegramChatAdmin allows only creator and administrator', () => {
  assert.equal(isTelegramChatAdmin('creator'), true);
  assert.equal(isTelegramChatAdmin('administrator'), true);
  assert.equal(isTelegramChatAdmin('member'), false);
  assert.equal(isTelegramChatAdmin('restricted'), false);
  assert.equal(isTelegramChatAdmin(undefined), false);
});

test('hasTelegramVcManageRight enforces creator or administrator with can_manage_video_chats', () => {
  assert.equal(hasTelegramVcManageRight({ status: 'creator' }), true);
  assert.equal(
    hasTelegramVcManageRight({ status: 'administrator', can_manage_video_chats: true }),
    true
  );
  assert.equal(
    hasTelegramVcManageRight({ status: 'administrator', can_manage_video_chats: false }),
    false
  );
  assert.equal(hasTelegramVcManageRight({ status: 'administrator' }), false);
  assert.equal(hasTelegramVcManageRight({ status: 'member', can_manage_video_chats: true }), false);
  assert.equal(hasTelegramVcManageRight(null), false);
});

test('getConfiguredApiUrl and getConfiguredMirrors enforce single external API_URL with zero hardcoded defaults', () => {
  assert.equal(getConfiguredApiUrl(''), '');
  assert.deepEqual(getConfiguredMirrors(''), []);
  assert.equal(getConfiguredApiUrl('https://api.example.com/'), 'https://api.example.com');
  assert.deepEqual(getConfiguredMirrors('https://api.example.com/'), ['https://api.example.com']);
  assert.equal(getConfiguredApiUrl('http://127.0.0.1:8080'), '');
  assert.equal(isAllowedExternalBaseUrl('http://127.0.0.1:8080'), false);
  assert.equal(isAllowedExternalBaseUrl('http://169.254.169.254/latest'), false);
  assert.equal(isAllowedExternalBaseUrl('https://api.example.com'), true);
  assert.equal(buildSafeTrackSlug('../../etc/passwd'), '______etc_passwd');
});
