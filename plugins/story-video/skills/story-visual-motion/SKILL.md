---
name: story-visual-motion
description: story-video의 실사 motion 화면(style.mode "motion")을 만든다. mflux와 로컬 모델(z-image-turbo, flux2-klein)로 오프라인에서 실사풍 장면 그림과 자세·시선이 조금씩 다른 키프레임을 그리고, 장면마다 키프레임 디졸브(또는 움직임 보간)와 느린 카메라를 넣은 video.mp4를 만든다. 실제 사건, 10분 세로 영상에 어울린다. "실사로 자연스럽게 움직이게", "로컬 모델로 그려줘", "키프레임 그려줘", "--engine local", "motion 모드" 같은 요청이나 story-video 3·4·7단계(motion)에 쓴다.
---

# 7. 화면: 실사 motion

명령 안의 `<플러그인>`은 `${CLAUDE_PLUGIN_ROOT}`(비어 있으면 이 스킬 기본 폴더의 `../..`)다. `<에피소드>`는 `story.json`이 있는 폴더다. 화풍 고르기와 장면 그림 확인은 `story-visual`을 따르고, 이 스킬은 그 위에 얹는 움직임만 다룬다.

| | |
|---|---|
| 입력 | `story.json`(`style: {"mode":"motion","engine":"local","preset":"photoreal"}`, 장면별 `keys`), `out/timeline.json`, `~/.config/story-video/art.env`(로컬 모델 경로) |
| 출력 | `art/<format>/<id>.png`, `art/<format>/keys/<id>-<번호>.png`, `out/<format>/video.mp4` |
| 다음 | `story-finish` |

## 자연스러운 움직임 (`style.mode: "motion"`)

구성·대본 단계에서 시간표를 만들기 전에 화풍과 장면별 키프레임을 정한다. 예시는 `examples/mini-motion/story.json`에 있다.

```json
"style": {"mode": "motion", "engine": "local", "preset": "photoreal"}
```

- 장면의 `keys`에 자세, 시선, 손 위치처럼 조금씩 달라지는 동작을 영어로 0~3개 적는다. 눈 깜빡임처럼 빠른 동작은 그림을 겹칠 때 잔상이 생기기 쉬우므로 피한다.
- `keys`를 생략하면 자세와 시선을 조금 바꾸는 키프레임 한 장을 만든다. `"keys": []`를 쓰면 장면 그림 한 장에 느린 카메라만 적용한다.
- 키프레임은 `art/<format>/keys/<id>-<번호>.png`에 생긴다. 각 그림에 전환을 포함해 최소 4초를 배정하고, 장면 길이에 맞는 수만큼 앞에서부터 쓴다. 기본 전환은 1.5초 디졸브다. `style.interp: "mci"`를 쓰면 움직임 보간을 시도하고, 실패한 전환은 디졸브로 바꾼다. `mci`는 전환마다 십여 초와 약 1GB 메모리를 쓰므로 `build.mjs --jobs 1`로 돌린다.

## 로컬 그림 엔진 (`--engine local`)

mflux와 로컬 모델을 준비하고 `~/.config/story-video/art.env`에 실제로 존재하는 모델의 절대 경로를 쓴다. 설정 파일을 따로 쓰려면 `STORY_VIDEO_ART_ENV`에 경로를 준다. 각 작업에는 해당 모델의 경로가 필요하다.

```dotenv
ZIMAGE_MODEL=/path/to/z-image-turbo-q4
FLUX2_MODEL=/path/to/flux2-klein-4b
```

플러그인 폴더에서 장면 그림을 먼저 그린다. `--keys`는 대본의 `style.engine`에서 `local`을 읽고, 장면 그림을 바탕으로 키프레임을 만든다.

```bash
node scripts/art.mjs ep --engine local
node scripts/art.mjs ep --keys
node scripts/build.mjs ep visual
```

- 엔진은 `--engine`, `style.engine`, 기본값 `codex` 순으로 고른다. 로컬 모델은 오프라인에서 한 장씩 실행한다. 다른 mflux 작업이 끝난 뒤 시작한다. 저메모리 옵션이 필요하면 `--low-ram`을 붙인다.
- `--dry-run`으로 모델 없이 요청문을 확인할 수 있다. `--only`로 장면을 고르고, `--force`로 기존 그림을 다시 만든다. 컷씬 시트는 `--engine codex --anim`으로 그린다.
- 장면 그림은 한 장에 약 5분, 키프레임은 한 장에 약 3분으로 잡는다. 장면 40개와 키프레임 40개를 쓰는 10분 영상은 약 5시간 반이 걸릴 수 있다.
- 화면 설정을 바꾼 뒤에는 `node scripts/build.mjs ep timeline --voices ep/out/voices.json`으로 시간표를 갱신하고 `visual`을 실행한다. `say`로 낭독한 편은 `timeline`에 `--provider say`를 붙인다.

## 확인

- 장면 그림은 `story-visual`의 「확인」대로 `contact.jpg`를 본다.
- motion 모드는 장면당 키프레임 전환 평균과 전환이 없는 장면 수를 보여 준다. 필요한 키프레임 파일이 빠지면 경고한다.
