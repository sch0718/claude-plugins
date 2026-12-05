# panel-motion

웹툰이나 게임 컷씬의 정지 그림(칸)마다 Codex로 원본에서 작은 변화 하나만 준 동작 그림 4장을 그리고, 대사 시각에 맞춘 입 맞춤·깜빡임·바람 같은 넘김 순서로 재생 자료나 영상을 만드는 개인용 Claude Code 플러그인이에요.

- 칸 해상도와 얼굴이 원본 그대로 남아요. 한 그림 안에 여러 칸을 새로 그리는 시트 방식보다 얼굴이 덜 흔들려요.
- 결과물은 재생 자료 `out/live.json`(원본+동작 그림 4장과 넘김 시각)과 webp, 또는 음성·한글 자막을 넣은 `out/video.mp4`, 자막 `video.srt`, 휴대폰용 `video-phone.mp4`예요.

## 설치

필요한 것: Claude Code, [uv](https://docs.astral.sh/uv/)(Pillow를 그때그때 받아 씀), Codex CLI(그림), ffmpeg·ffprobe(영상), 한글 글꼴(기본 macOS AppleSDGothicNeo).

```
/plugin marketplace add sch0718/claude-plugins
/plugin install panel-motion@sch0718-plugins
```

## 스킬

| 스킬 | 하는 일 |
|---|---|
| `panel-motion` | 동작 지시문·넘김 쓰기, 점검, Codex로 그리기, 검수 시트, 다시 그리기·부분 붙여 넣기, `live.json`·webp 내보내기 |
| `panel-video` | 칸을 이어 붙이고 음성·자막을 얹어 세로(기본)·가로 영상과 휴대폰용 축소본 만들기 |

「컷씬 칸에 움직임 넣어줘」, 「입 맞춤 애니메이션」, 「동작 그림으로 영상 만들어줘」처럼 말하면 돼요. 스크립트는 `scripts/pm.py` 하나이고 `check`, `draw`, `sheet`, `paste`, `export`, `video` 명령이 있어요.

## 시험

```
uv run -q --with pillow python3 -m unittest discover -s plugins/panel-motion/tests
```

## 라이선스

[PolyForm Noncommercial 1.0.0](LICENSE)
