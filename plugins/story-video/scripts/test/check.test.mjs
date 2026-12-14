import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdirSync, mkdtempSync, rmSync, utimesSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';

function episode(t, extra = {}) {
  const ep = mkdtempSync(path.join(os.tmpdir(), 'story-video-check-'));
  t.after(() => rmSync(ep, { recursive: true, force: true }));
  mkdirSync(path.join(ep, 'out'));
  const line = { who: 'narr', t: '나무가 있다.' };
  const scenes = [{ id: 's01', beat: '기', lines: [line] }];
  writeFileSync(path.join(ep, 'story.json'), JSON.stringify({ format: 'shorts', scenes, ...extra }));
  const timeline = data => writeFileSync(path.join(ep, 'out', 'timeline.json'), JSON.stringify(data));
  const check = (...flags) => spawnSync(process.execPath, [path.join(import.meta.dirname, '../check.mjs'), ep, ...flags], { encoding: 'utf8' });
  return { ep, timeline, check };
}

test('쇼츠 상한은 시간표 길이에 적용하며 옵션으로 올릴 수 있다', t => {
  const { timeline, check } = episode(t);
  timeline({ total: 200 });
  const standard = check();
  assert.equal(standard.status, 1, standard.stderr);
  assert.match(standard.stdout, /시간표 길이가.*범위를 벗어났다/);
  assert.match(standard.stdout, /쇼츠 길이.*상한 180초/);

  const long = check('--min', '190', '--max', '660');
  assert.equal(long.status, 0, long.stderr);
  assert.doesNotMatch(long.stdout, /길이가.*범위를 벗어났다|쇼츠 길이.*상한/);
  assert.equal(check('--max', '200').status, 0);
});

test('쇼츠 오류 상한은 --max가 180초보다 낮아도 180초 아래로 내려가지 않는다', t => {
  const { timeline, check } = episode(t);
  timeline({ total: 177 });
  const result = check('--min', '160', '--max', '175');
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /시간표 길이가.*범위를 벗어났다/);
  assert.doesNotMatch(result.stdout, /쇼츠 길이.*상한/);
});

test('시간표가 없으면 어림 길이로 범위를 판정한다', t => {
  const { check } = episode(t);
  const result = check('--min', '100');
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /어림 길이가.*범위를 벗어났다/);
});

test('motion 점검은 배정된 전환만 세고 recap은 전환 없는 장면으로 센다', t => {
  const lines = [{ who: 'narr', t: '나무가 있다.' }];
  const { ep, timeline, check } = episode(t, { style: { mode: 'motion' }, recap: '지난 이야기.',
    scenes: [{ id: 's01', keys: ['turn', 'look'], lines }, { id: 's02', keys: [], lines }] });
  timeline({ total: 15, scenes: [
    { id: 'recap', art: 's01', dur: 3, lines: [] },
    { id: 's01', art: 's01', dur: 10, lines: [] },
    { id: 's02', art: 's02', dur: 2, lines: [] },
  ] });
  const dir = path.join(ep, 'art', 'shorts');
  mkdirSync(path.join(dir, 'keys'), { recursive: true });
  for (const file of ['s01.png', 's02.png', 'keys/s01-1.png', 'keys/s01-3.png']) writeFileSync(path.join(dir, file), '');
  const result = check();
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /s01 키프레임 2번이 없다/);
  assert.doesNotMatch(result.stdout, /키프레임 [13]번이 없다|정지 구간/);
  assert.match(result.stdout, /장면당 키프레임 전환 평균 0\.3회 · 키프레임 없는 장면 2개/);
});

test('motion 점검은 장면 그림보다 오래된 키프레임을 경고한다', t => {
  const lines = [{ who: 'narr', t: '나무가 있다.' }];
  const { ep, timeline, check } = episode(t, { style: { mode: 'motion' },
    scenes: [{ id: 's01', keys: ['turn'], lines }] });
  timeline({ total: 10, scenes: [{ id: 's01', art: 's01', dur: 10, lines: [] }] });
  const dir = path.join(ep, 'art', 'shorts');
  mkdirSync(path.join(dir, 'keys'), { recursive: true });
  for (const file of ['s01.png', 'keys/s01-1.png']) writeFileSync(path.join(dir, file), '');
  utimesSync(path.join(dir, 'keys/s01-1.png'), 1, 1);
  const result = check();
  assert.equal(result.status, 0, result.stderr);
  assert.match(result.stdout, /s01 키프레임 1번이 장면 그림보다 오래됐다\(--keys로 다시 만든다\)/);
});

test('motion 대본의 키프레임 설정이 잘못되면 점검이 실패한다', t => {
  const { check } = episode(t, { style: { mode: 'motion' },
    scenes: [{ id: 's01', keys: [''], lines: [{ who: 'narr', t: '나무가 있다.' }] }] });
  const result = check();
  assert.equal(result.status, 1, result.stderr);
  assert.match(result.stdout, /대본이나 화면 형식.*s01.*keys/);
});

test('컷씬 쇼츠 자막이 최대 줄 수를 넘으면 잘림 문제로 알리고 두 줄 넘음은 한 줄로 묶는다', t => {
  const { check } = episode(t, { style: { mode: 'cutscene' }, scenes: [{ id: 's01', beat: '기', lines: [
    { who: 'narr', t: '사육사들은 밤새 코끼리 곁을 지키며 아무 말 없이 오래도록 기다리고 또 기다렸다.' },
    { who: 'narr', t: '사육사들은 밤새 코끼리 곁을 말없이 지키며 기다렸다.' },
  ] }] });
  const result = check();
  assert.equal(result.status, 1, result.stderr);
  assert.match(result.stdout, /문제 · 잘림 · s01 1번 문장의 자막이 4줄이라 3줄 뒤가 「…」로 잘린다/);
  assert.match(result.stdout, /자막이 2줄을 넘을 수 있는 문장 1개\(s01 2번 문장\)/);
});
