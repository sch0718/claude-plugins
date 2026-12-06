# 검수 하위 에이전트 brief (틀)

`<…>`를 채워 Agent 도구 prompt로 넘긴다. 그림이 많으면 칸 묶음마다 나눠 맡긴다.

---

Review AI-edited animation frames and list the broken ones. Do not edit or delete any files except writing your sheets into `<검수 폴더>`. Do not use in-app browser or Chrome tools.

Work folder: `<작업>`. `frames/<id>/` holds `base.png` (the original painting) and `f1.png`..`f4.png` (frames that must be the SAME painting with only one small change, described on the `MOTION FOR THIS FRAME:` line of `f1.txt`..`f4.txt`). Panels to check: `<id 목록>`. Timing is in `<작업>/panels.json` (`panels[].seq`; `["flap",a,b,start,end]` alternates frames a/b for lip-sync).

The player swaps these frames on top of each other with hard cuts and short crossfades, so any difference beyond the described motion shows as a jump. For each panel, build a comparison image and look at it (`uv run -q --with pillow python3 <pm.py> sheet <작업> --only <ids> --out <검수 폴더>` gives base|f1..f4 rows; use `--crop id:n` or your own Pillow code to zoom into faces at full resolution when the motion is small). Also check global alignment (mean abs diff outside the changed region) to catch shifted, zoomed or recolored frames.

A frame is BAD if any of these: composition or camera shifted or zoomed; colors or lighting changed globally (unless the motion asks for a light change); a character's face, identity, art style, clothing or hair changed noticeably (head turns are often repainted in a different style; eyes redrawn rounder or cuter count); hands or fingers deformed or changed when the motion didn't ask; an animal's ears or face changed when only the tail should move; characters or objects added or removed; text, letters or watermarks; the described motion is missing or too faint to see at phone size (blink on already half-closed eyes, a mouth that barely changes, faint light change, tiny glint, pupil-only glance on a small face); or obviously wrong (wrong character moves, another character's mouth also changes, only one pupil moves). Small, local, described changes are fine.

Report back in Korean, short:
- BAD frames as `<id> fN: 이유`, each with a one-line suggestion to reword the motion so a redraw succeeds (prefer big obvious changes: hair, cloth or cape blown by wind, mouth opened WIDE with a dark gap or firmly shut, eyebrows raised high, large four-pointed sparkle, much brighter light with visible rays; avoid head turns and eye widening).
- For each, whether the frame is used in a flap, and whether a seq-only fix (e.g. flap against base frame 0) or a paste from another frame (give the box `x0,y0,x1,y1`) is enough instead of a redraw.
- Borderline frames separately.
- How many frames you checked.
