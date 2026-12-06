---
name: panel-video
description: panel-motion으로 만든 칸 동작 그림(원본+f1~f4)과 넘김 순서(seq)를 대사 음성·한글 자막과 함께 영상(mp4, 세로 1080×1920 기본, 가로 가능)으로 굽고 자막 파일(srt)과 휴대폰용 축소본도 만든다. 게임 컷씬을 영상으로 뽑을 때, 웹툰을 움직이는 영상으로 만들 때 쓴다. "컷씬을 영상으로", "동작 그림으로 영상 만들어줘", "칸 애니메이션 영상", "움직이는 웹툰 영상", "휴대폰으로 볼 수 있게 영상으로" 같은 요청에 쓴다. 그림이 아직 없으면 먼저 panel-motion을 쓴다.
---

# 칸 동작 그림 영상

panel-motion 작업 폴더(`panels.json`, `frames/<id>/base.png·f1~f4.png`)를 그대로 받아 칸을 차례로 이어 붙인 영상을 만든다. 명령의 `<pm>`과 `<작업>`은 panel-motion 스킬과 같다(`uv run -q --with pillow python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pm.py`).

필요한 것: ffmpeg·ffprobe, uv, 한글 글꼴(기본 macOS `AppleSDGothicNeo.ttc`, 다른 기기는 `--font`).

## 만들기

```bash
<pm> check <작업>                                  # 넘김·대사 점검
<pm> video <작업> --phone                           # 세로 1080×1920, 30fps → out/video.mp4·video.srt·video-phone.mp4
<pm> video <작업> --size 1920x1080 --out <작업>/out/wide.mp4   # 가로
<pm> video <작업> --only p03,p04 --fps 10           # 몇 칸만 빨리 미리 보기 → out/video-part.mp4
```

- **칸 길이:** `hold`와 「줄 시작 `t` + 줄 길이 `ms`와 음성 길이 중 긴 것」 중 큰 값에 `--gap`(기본 400ms)을 더한다. 칸은 끊김 없이 이어진다.
- **그림:** 시각마다 seq에서 마지막으로 시작한 그림을 보여 주고, 페이드가 있으면 앞 그림과 섞는다. 그림이 없는 번호는 원본으로 대신하고 알린다. 칸 비율이 화면과 다르면 칸 전체를 보이게 줄이고, 빈 곳은 그 칸을 흐리고 어둡게 깐다(`--bg black`이면 검정).
- **소리:** 줄마다 `voice`를 칸 시작 + `t`에 얹는다. 앞 줄 음성과 겹치면 경고만 한다. `t`를 늦춰 다시 만든다. 효과음·배경음은 넣지 않는다.
- **자막:** 줄의 `text`를 화면 아래에 흰 글씨·검은 테두리로 굽는다. 끄려면 `--no-subs`. 같은 시각의 자막이 `out/video.srt`에도 생긴다.
- **휴대폰용:** `--phone`이면 짧은 변 720px, 약 600kbps로 줄인 `-phone.mp4`를 만든다(1분에 약 4MB).
- 속도: 1분짜리 세로 영상이 M2에서 약 30초 걸린다. ffmpeg 인코딩은 무거운 작업이므로 다른 무거운 작업과 겹치지 않게 돌린다.

## 확인

1. `ffprobe`로 길이·해상도·소리 트랙을 본다.
2. 몇 시각의 화면을 뽑아 본다. 예: `ffmpeg -ss 12 -i out/video.mp4 -frames:v 1 peek.jpg`. 입 맞춤 중인 칸과 페이드 중인 칸을 하나씩 본다.
3. 사용자에게는 휴대폰용을 보낸다. 올리기(YouTube 등)는 사용자가 확인한 뒤에만 한다.
