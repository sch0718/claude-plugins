# panel-motion

칸 동작 그림과 그 영상을 만드는 Claude Code 플러그인(마켓플레이스 `sch0718/claude-plugins`의 `plugins/panel-motion`, PolyForm Noncommercial). 스크립트는 `scripts/pm.py` 하나, 스킬은 `skills/panel-motion`(그림·내보내기)과 `skills/panel-video`(영상)이다.

- 끝내기 전에 `uv run -q --with pillow python3 -m unittest discover -s plugins/panel-motion/tests`와 저장소 루트의 `python3 -m unittest discover -s tests`를 통과시킨다. 시험은 Codex를 부르지 않는다(`draw --dry-run`과 가짜 그림).
- 프로젝트별 자료 변환(컷씬 JSON → `panels.json`)이나 게임 반영 스크립트는 넣지 않는다. 그건 각 프로젝트에 둔다.
- 실패 사례와 처방은 `skills/panel-motion/references/motion-guide.md` 한곳에만 쓴다.
- 릴리스할 때 `.claude-plugin/plugin.json`의 `version`과 저장소 루트 `.claude-plugin/marketplace.json`의 panel-motion 항목을 함께 고친다.
