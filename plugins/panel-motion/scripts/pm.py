"""칸 동작 그림(panel-motion) 도구.

정지 그림(칸) 위에 작은 변화만 준 그림 4장(f1~f4)을 Codex로 그리고, 대사 시각에 맞춘
넘김 순서(seq)로 재생 자료나 영상을 만든다.

    uv run -q --with pillow python3 pm.py <명령> <작업 폴더> [옵션]

명령: check, draw, sheet, paste, export, video. 작업 폴더에는 panels.json이 있다(SKILL.md 참고).
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

FRAMES = 4
FLAP_STEPS = (170, 120, 210, 140, 190, 130, 230, 150)
KEEP = ("Keep the exact same painted style, brush texture, line weight and lighting as base.png; "
        "do not repaint any face in a different style; every person must stay recognisably the same.")
TEMPLATE = """EDIT the image base.png in this directory (open it first). Create ONE new image and save it as f{n}.png in the current directory (PNG, exactly the same pixel size as base.png, opaque). Do not create or edit any other file. Do not overwrite any existing file.

This new image is animation frame {n} of a short hand-drawn animation made from base.png. It must look like the SAME drawing with only a small change, as in traditional 2D animation in-betweens: keep the exact same camera, composition, background, lighting, colors, line style, every character's position, face, hair, clothing and proportions. Only change what the motion below describes. Do not add or remove characters or objects. Keep hands and fingers exactly as in base.png unless the motion says otherwise, with five fingers per hand. ABSOLUTELY NO text, letters, speech bubbles, signatures or watermarks.

MOTION FOR THIS FRAME: {motion}

{extra}If the result is not exactly the same size as base.png, resize it before saving.
"""
CODEX_APP = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"
FONT = "/System/Library/Fonts/AppleSDGothicNeo.ttc"
MIN_FREE_GB = 10


# ---------- 공통 ----------

def load(work):
    path = os.path.join(work, "panels.json")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data.setdefault("panels", [])
    return data


def panel_dir(work, pid):
    return os.path.join(work, "frames", pid)


def frame_paths(work, pid):
    d = panel_dir(work, pid)
    return [os.path.join(d, "base.png")] + [os.path.join(d, f"f{i}.png") for i in range(1, FRAMES + 1)]


def pick_panels(data, only):
    ids = set(only.split(",")) if only else None
    return [p for p in data["panels"] if ids is None or p["id"] in ids]


def flap(a, b, start, end, steps=FLAP_STEPS):
    """입 모양 a(벌림)·b(다묾)를 불규칙한 박자로 번갈아 넣는다."""
    out, t, i = [], start, 0
    while t < end:
        out.append([a if i % 2 == 0 else b, t, 0])
        t += steps[i % len(steps)]
        i += 1
    return out


def expand(seq):
    out = []
    for s in seq:
        out += flap(*s[1:]) if s[0] == "flap" else [list(s) + [0] * (3 - len(s))]
    return sorted(out, key=lambda s: s[1])


def line_end(line, voice_ms=0):
    return line["t"] + max(line.get("ms", 0), voice_ms)


def panel_ms(p, voice_ms=None, gap=0):
    """칸 길이: hold와 (줄 시작 + 줄 길이·음성 길이 중 긴 것) 중 큰 값 + gap."""
    voice_ms = voice_ms or {}
    ends = [line_end(l, voice_ms.get(i, 0)) for i, l in enumerate(p.get("lines", []))]
    base = max([p.get("hold", 0)] + ends)
    return (base or 3000) + gap


def pick(seq, ms):
    """칸 시각 ms에 보일 두 그림(from, to)과 섞는 비율 k(0~1)."""
    frm, to, k, pat, pfade = 0, 0, 1.0, 0, 0
    for frame, at, fade in seq:
        if at > ms:
            break
        # 앞 페이드가 이 항목 시작 전에 끝났으면 앞 그림에서, 아니면 그 전 그림에서 섞는다
        frm, to = (to if pfade <= 0 or at - pat >= pfade else frm), frame
        pat, pfade = at, fade
        k = 1.0 if fade <= 0 else min(1.0, (ms - at) / fade)
    if frm == to:
        k = 1.0
    return frm, to, k


# ---------- check ----------

def check(data, work=None):
    """panels.json을 점검해 (오류, 경고) 목록을 돌려준다."""
    errors, warns = [], []
    seen = set()
    for p in data["panels"]:
        pid = p.get("id")
        if not pid or pid in seen:
            errors.append(f"{pid}: id가 없거나 겹침")
            continue
        seen.add(pid)
        if work and not os.path.exists(os.path.join(work, p.get("img", ""))):
            errors.append(f"{pid}: img 파일 없음 ({p.get('img')})")
        motions = p.get("motions", [])
        if len(motions) != FRAMES or not all(isinstance(m, str) and m.strip() for m in motions):
            errors.append(f"{pid}: motions는 글 {FRAMES}개여야 함")
        seq = p.get("seq", [])
        dur = panel_ms(p)
        prev, used = -1, set()
        for s in seq:
            if s and s[0] == "flap":
                if len(s) != 5:
                    errors.append(f"{pid}: flap은 [\"flap\", 벌림, 다묾, 시작, 끝]")
                    continue
                frames, start, end = s[1:3], s[3], s[4]
                if end <= start:
                    errors.append(f"{pid}: flap 끝이 시작보다 빠름 {s}")
                talk = [l for l in p.get("lines", []) if l.get("who")]
                if p.get("lines") and not any(l["t"] - 50 <= start and end <= line_end(l) + 50 for l in talk):
                    warns.append(f"{pid}: flap {start}~{end}ms가 어느 인물 대사(who 있는 줄) 안에도 들지 않음")
            else:
                if len(s) not in (2, 3):
                    errors.append(f"{pid}: seq 항목은 [그림, 시작ms, 페이드ms] {s}")
                    continue
                frames, start = [s[0]], s[1]
            if any(not isinstance(f, int) or not 0 <= f <= FRAMES for f in frames):
                errors.append(f"{pid}: 그림 번호는 0~{FRAMES} {s}")
            if start < prev:
                errors.append(f"{pid}: seq가 시작 시각 순서가 아님 {s}")
            if not 0 <= start <= dur:
                errors.append(f"{pid}: 시작 {start}ms가 칸 길이 0~{dur}ms 밖")
            prev = start
            used.update(frames)
        missing = sorted(set(range(1, FRAMES + 1)) - used)
        if missing:
            warns.append(f"{pid}: seq에 쓰지 않은 그림 f{missing}")
        flat = expand(seq) if not any(e for e in errors if e.startswith(f"{pid}:")) else []
        for i, (frame, at, fade) in enumerate(flat[:-1]):
            nxt = flat[i + 1]
            in_flap = any(s[0] == "flap" and s[3] <= at < s[4] for s in seq if s)
            if frame and not in_flap and nxt[1] - at < 300 and max(fade, nxt[2]) < 250:
                warns.append(f"{pid}: f{frame}가 {at}ms에 {nxt[1] - at}ms만 보임(깜빡임이 아니면 빼거나 페이드 250ms 이상)")
    return errors, warns


def cmd_check(a):
    data = load(a.work)
    errors, warns = check(data, a.work)
    for w in warns:
        print("경고:", w)
    for e in errors:
        print("오류:", e)
    print(f"칸 {len(data['panels'])}개, 오류 {len(errors)}, 경고 {len(warns)}")
    return 1 if errors else 0


# ---------- draw ----------

def codex_bin():
    return os.environ.get("CODEX_BIN") or shutil.which("codex") or (CODEX_APP if os.path.exists(CODEX_APP) else None)


def free_gb(path):
    return shutil.disk_usage(path).free / 1e9


def prompt(data, p, n):
    keep = data.get("keep", KEEP)
    extra = data.get("extra", "Everyone in this story is an adult. No gore, no blood.")
    motion = p["motions"][n - 1].strip()
    if keep and keep not in motion:
        motion += " " + keep
    return TEMPLATE.format(n=n, motion=motion, extra=(extra + " ") if extra else "")


def to_size(path, size):
    from PIL import Image
    im = Image.open(path)
    if im.size != size or im.mode != "RGB":
        im.convert("RGB").resize(size, Image.LANCZOS).save(path)


def reject(work, pid, n, tag):
    src = os.path.join(panel_dir(work, pid), f"f{n}.png")
    if not os.path.exists(src):
        return None
    os.makedirs(os.path.join(work, "rejected"), exist_ok=True)
    k = 1
    while os.path.exists(dst := os.path.join(work, "rejected", f"{pid}-f{n}-{tag}{k}.png")):
        k += 1
    shutil.move(src, dst)
    return dst


def drawing(work):
    """살아 있는 draw의 잠금이 있으면 True. 죽은 draw가 남긴 잠금은 지운다."""
    lock = os.path.join(work, "logs", "draw.lock")
    try:
        pid = int(open(lock).read().strip())
        os.kill(pid, 0)
        return True
    except (FileNotFoundError, ValueError, ProcessLookupError):
        if os.path.exists(lock):
            os.remove(lock)
        return False
    except PermissionError:
        return True


def cmd_draw(a):
    from PIL import Image
    if not a.dry_run and drawing(a.work):
        print("이 작업 폴더에서 draw가 이미 돌고 있습니다.")
        return 1
    data = load(a.work)
    errors, _ = check(data, a.work)
    if errors:
        print("panels.json 오류부터 고치세요:", *errors, sep="\n  ")
        return 1
    panels = {p["id"]: p for p in pick_panels(data, a.only)}
    redo = [x.split(":") for x in a.redo.split(",")] if a.redo else []
    for pid, n in redo:
        if pid not in panels:
            print(f"{pid}: panels.json에 없음")
            return 1
        moved = reject(a.work, pid, int(n), "r")
        txt = os.path.join(panel_dir(a.work, pid), f"f{n}.txt")
        if os.path.exists(txt):
            os.remove(txt)
        print(f"{pid} f{n}: 다시 그림" + (f" (전 그림 → {os.path.relpath(moved, a.work)})" if moved else ""))
    if redo:
        panels = {pid: panels[pid] for pid, _ in redo}
    codex = codex_bin()
    if not codex and not a.dry_run:
        print("codex를 찾지 못함. CODEX_BIN에 경로를 주세요.")
        return 1
    tasks = []
    for pid, p in panels.items():
        d = panel_dir(a.work, pid)
        os.makedirs(d, exist_ok=True)
        base = os.path.join(d, "base.png")
        if not os.path.exists(base):
            Image.open(os.path.join(a.work, p["img"])).convert("RGB").save(base)
        size = Image.open(base).size
        wanted = {int(n) for q, n in redo if q == pid} or set(range(1, FRAMES + 1))
        for n in sorted(wanted):
            f = os.path.join(d, f"f{n}.png")
            if os.path.exists(f):
                to_size(f, size)  # 지우지 않고 크기만 맞춘다(그리는 중 붙여 넣은 그림을 지우지 않게)
                continue
            # 아직 없는 그림은 요청문을 panels.json에서 매번 새로 쓴다
            open(os.path.join(d, f"f{n}.txt"), "w", encoding="utf-8").write(prompt(data, p, n))
            tasks.append((pid, n, size))
    print(f"그릴 그림 {len(tasks)}장" + (" (요청문만 씀)" if a.dry_run else f", 동시에 {a.workers}장"))
    if a.dry_run or not tasks:
        return 0
    logs = os.path.join(a.work, "logs")
    os.makedirs(logs, exist_ok=True)
    lock = os.path.join(logs, "draw.lock")
    open(lock, "w").write(str(os.getpid()))
    say = threading.Lock()
    failed = []

    def one(task):
        pid, n, size = task
        d = panel_dir(a.work, pid)
        out = os.path.join(d, f"f{n}.png")
        for attempt in (1, 2):
            waited = False
            while free_gb(a.work) < MIN_FREE_GB:
                if not waited:
                    with say:
                        print(f"디스크 남은 공간 {free_gb(a.work):.1f}GB: {MIN_FREE_GB}GB 넘을 때까지 기다림", flush=True)
                    waited = True
                time.sleep(60)
            cmd = [codex, "exec", "--skip-git-repo-check", "-s", "workspace-write"]
            if a.model:
                cmd += ["-m", a.model]
            cmd.append(open(os.path.join(d, f"f{n}.txt"), encoding="utf-8").read())
            with open(os.path.join(logs, f"{pid}-f{n}.log"), "w") as log:
                try:
                    subprocess.run(cmd, cwd=d, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, timeout=a.timeout)
                except subprocess.TimeoutExpired:
                    pass
            if os.path.exists(out):
                to_size(out, size)
                with say:
                    print(f"{pid} f{n} 됨", flush=True)
                return
            with say:
                print(f"{pid} f{n} 실패 (시도 {attempt})", flush=True)
        failed.append(f"{pid}:{n}")

    try:
        with ThreadPoolExecutor(a.workers) as pool:
            list(pool.map(one, tasks))
    finally:
        if os.path.exists(lock):
            os.remove(lock)
    if failed:
        print("못 그린 그림(다시 돌리면 이어서 그림):", ",".join(failed))
        return 1
    return 0


# ---------- sheet ----------

def cmd_sheet(a):
    from PIL import Image, ImageChops, ImageDraw
    data = load(a.work)
    out = a.out or os.path.join(a.work, "sheets")
    os.makedirs(out, exist_ok=True)
    rows = []
    if a.crop:
        for pid, n in (x.split(":") for x in a.crop.split(",")):
            b = Image.open(frame_paths(a.work, pid)[0]).convert("RGB")
            f = Image.open(frame_paths(a.work, pid)[int(n)]).convert("RGB")
            d = ImageChops.difference(b, f).convert("L")
            bb = d.point(lambda v: 255 if v > 25 else 0).getbbox()
            if bb:
                pad = 60
                bb = (max(0, bb[0] - pad), max(0, bb[1] - pad), min(b.width, bb[2] + pad), min(b.height, bb[3] + pad))
            else:
                bb = (0, 0, b.width, b.height)
            cb, cf = b.crop(bb), f.crop(bb)
            s = min(560 / cb.width, 300 / cb.height)
            sz = (max(1, int(cb.width * s)), max(1, int(cb.height * s)))
            r = Image.new("RGB", (1140, sz[1] + 22), "white")
            ImageDraw.Draw(r).text((4, 4), f"{pid} f{n}  base | f{n}  box={bb}", fill="black")
            r.paste(cb.resize(sz), (0, 22))
            r.paste(cf.resize(sz), (580, 22))
            rows.append(r)
        per, name = 4, "crop"
    else:
        for p in pick_panels(data, a.only):
            paths = frame_paths(a.work, p["id"])
            if not os.path.exists(paths[0]):
                continue
            b = Image.open(paths[0]).convert("RGB")
            h = 260
            w = int(b.width * h / b.height)
            r = Image.new("RGB", (w * 5 + 40, h + 22), "white")
            dr = ImageDraw.Draw(r)
            notes = []
            for i, path in enumerate(paths):
                if not os.path.exists(path):
                    notes.append(f"f{i} 없음")
                    continue
                im = Image.open(path).convert("RGB")
                if i:
                    diff = ImageChops.difference(b, im.resize(b.size)).convert("L")
                    mean = sum(diff.getdata()) / (diff.width * diff.height)
                    notes.append(f"f{i} {mean:.1f}" + (" 약함?" if mean < 0.3 else ""))
                r.paste(im.resize((w, h)), (i * (w + 10), 22))
            dr.text((4, 4), f"{p['id']}  base | f1 | f2 | f3 | f4   차이 평균: {', '.join(notes)}", fill="black")
            rows.append(r)
        per, name = 6, "sheet"
    for i in range(0, len(rows), per):
        group = rows[i:i + per]
        s = Image.new("RGB", (max(x.width for x in group), sum(x.height for x in group)), "white")
        y = 0
        for x in group:
            s.paste(x, (0, y))
            y += x.height
        s.save(os.path.join(out, f"{name}{i // per:02d}.jpg"), quality=82)
    print(f"{len(rows)}줄 → {out}")
    return 0


# ---------- paste ----------

def cmd_paste(a):
    from PIL import Image, ImageDraw, ImageFilter
    if drawing(a.work):
        print("draw가 도는 중입니다. 끝난 뒤에 붙여 넣으세요.")
        return 1
    paths = frame_paths(a.work, a.id)
    target = paths[a.n]
    src = Image.open(paths[a.src]).convert("RGB")
    dst = Image.open(target).convert("RGB")
    os.makedirs(os.path.join(a.work, "rejected"), exist_ok=True)
    k = 1
    while os.path.exists(bak := os.path.join(a.work, "rejected", f"{a.id}-f{a.n}-prepaste{k}.png")):
        k += 1
    shutil.copy(target, bak)
    box = tuple(int(v) for v in a.box.split(","))
    mask = Image.new("L", dst.size, 0)
    ImageDraw.Draw(mask).rectangle(box, fill=255)
    if a.blur:
        mask = mask.filter(ImageFilter.GaussianBlur(a.blur))
    Image.composite(src.resize(dst.size), dst, mask).save(target)
    print(f"{a.id} f{a.n}: f{a.src}의 {box}를 붙여 넣음 (전 그림 → {os.path.relpath(bak, a.work)})")
    return 0


# ---------- export ----------

def cmd_export(a):
    from PIL import Image
    data = load(a.work)
    out, skipped = [], []
    for p in pick_panels(data, a.only):
        paths = frame_paths(a.work, p["id"])
        if not all(map(os.path.exists, paths)):
            skipped.append(p["id"])
            continue
        frames = [os.path.relpath(x, a.work) for x in paths]
        if a.webp:
            os.makedirs(a.webp, exist_ok=True)
            size = (p["w"], p["h"]) if p.get("w") and p.get("h") else Image.open(paths[0]).size
            frames = [p["img"]]
            for i, path in enumerate(paths[1:], 1):
                dst = os.path.join(a.webp, f"{p['id']}-k{i}.webp")
                if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(path):
                    Image.open(path).convert("RGB").resize(size, Image.LANCZOS).save(dst, "WEBP", quality=a.quality, method=6)
                frames.append(os.path.relpath(dst, a.work))
        out.append({"id": p["id"], "frames": frames, "seq": expand(p.get("seq", []))})
    dst = os.path.join(a.work, "out", "live-part.json" if a.only else "live.json")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    json.dump({"panels": out}, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"{len(out)}칸 → {dst}" + (f"\n그림 4장이 다 없어 뺀 칸: {','.join(skipped)}" if skipped else ""))
    return 0


# ---------- video ----------

def probe_ms(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    try:
        return int(float(r.stdout.strip()) * 1000)
    except ValueError:
        return 0


def fit(im, size, bg):
    from PIL import Image, ImageEnhance, ImageFilter
    W, H = size
    s = min(W / im.width, H / im.height)
    fg = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    if bg == "blur":
        c = max(W / im.width, H / im.height)
        back = im.resize((round(im.width * c), round(im.height * c)), Image.BILINEAR)
        back = back.crop(((back.width - W) // 2, (back.height - H) // 2, (back.width - W) // 2 + W, (back.height - H) // 2 + H))
        canvas = ImageEnhance.Brightness(back.filter(ImageFilter.GaussianBlur(30))).enhance(0.45)
    else:
        canvas = Image.new("RGB", size, "black")
    canvas.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
    return canvas


def subtitle_layer(text, size, font_path):
    from PIL import Image, ImageDraw, ImageFont
    W, H = size
    fs = max(18, int(min(W, H) * 0.045))
    font = ImageFont.truetype(font_path, fs)
    layer = Image.new("RGBA", size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(layer)
    words, lines, cur = text.split(), [], ""
    for w in words:
        test = (cur + " " + w).strip()
        if dr.textlength(test, font=font) > W * 0.88 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = test
    lines.append(cur)
    y = H - int(H * 0.08) - len(lines) * int(fs * 1.35)
    for ln in lines:
        x = (W - dr.textlength(ln, font=font)) / 2
        dr.text((x, y), ln, font=font, fill="white", stroke_width=max(2, fs // 12), stroke_fill="black")
        y += int(fs * 1.35)
    return layer


def cmd_video(a):
    from PIL import Image
    data = load(a.work)
    panels = pick_panels(data, a.only)
    if not panels:
        print("만들 칸이 없습니다.")
        return 1
    if a.size == "panel":
        size = Image.open(os.path.join(a.work, panels[0]["img"])).size
        size = (size[0] // 2 * 2, size[1] // 2 * 2)
    else:
        size = tuple(int(v) for v in a.size.lower().split("x"))
    out = a.out or os.path.join(a.work, "out", "video-part.mp4" if a.only else "video.mp4")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    tmp = out + ".tmp"
    os.makedirs(tmp, exist_ok=True)
    plan, offset, voices, subs = [], 0, [], []
    for p in panels:
        vms = {}
        for i, l in enumerate(p.get("lines", [])):
            if l.get("voice"):
                v = os.path.join(a.work, l["voice"])
                if os.path.exists(v):
                    vms[i] = probe_ms(v)
                    voices.append((v, offset + l["t"]))
                else:
                    print(f"{p['id']}: 음성 없음 {l['voice']}")
        ends = sorted((l["t"], line_end(l, vms.get(i, 0))) for i, l in enumerate(p.get("lines", [])))
        for (s1, e1), (s2, _) in zip(ends, ends[1:]):
            if s2 < e1:
                print(f"{p['id']}: {s2}ms 줄이 앞 줄({e1}ms까지)과 겹침. t를 늦추세요.")
        for i, l in enumerate(p.get("lines", [])):
            if l.get("text"):
                subs.append((offset + l["t"], offset + line_end(l, vms.get(i, 0)), l["text"]))
        dur = panel_ms(p, vms, a.gap)
        plan.append((p, offset, dur))
        offset += dur
    total = offset
    # 자막 파일
    def ts(ms):
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    with open(os.path.splitext(out)[0] + ".srt", "w", encoding="utf-8") as f:
        for i, (s, e, t) in enumerate(subs, 1):
            f.write(f"{i}\n{ts(s)} --> {ts(e)}\n{t}\n\n")
    # 그림
    silent = os.path.join(tmp, "video.mp4")
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size[0]}x{size[1]}",
                            "-r", str(a.fps), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", str(a.crf),
                            "-pix_fmt", "yuv420p", silent], stdin=subprocess.PIPE)
    sub_cache, n_frames = {}, round(total * a.fps / 1000)
    for p, start, dur in plan:
        paths = frame_paths(a.work, p["id"])
        base_src = paths[0] if os.path.exists(paths[0]) else os.path.join(a.work, p["img"])
        base = Image.open(base_src).convert("RGB")
        imgs = []
        for i, path in enumerate(paths):
            if i and not os.path.exists(path):
                print(f"{p['id']}: f{i} 없음, 원본 그림으로 대신함")
            src = Image.open(path).convert("RGB").resize(base.size) if i and os.path.exists(path) else base
            imgs.append(fit(src, size, a.bg))
        seq = expand(p.get("seq", []))
        cache, last_key, last_bytes = {}, None, None
        f0, f1 = round(start * a.fps / 1000), round((start + dur) * a.fps / 1000)
        for fi in range(f0, min(f1, n_frames)):
            ms_video = fi * 1000 / a.fps
            frm, to, k = pick(seq, max(0, ms_video - start))
            k = round(k, 2)
            sub = next((t for s, e, t in subs if s <= ms_video < e), None) if a.subs else None
            key = (frm, to, k, sub)
            if key != last_key:
                if (frm, to, k) not in cache:
                    cache[(frm, to, k)] = imgs[to] if k >= 1 else Image.blend(imgs[frm], imgs[to], k)
                    if len(cache) > 64:
                        cache.pop(next(iter(cache)))
                im = cache[(frm, to, k)]
                if sub:
                    if sub not in sub_cache:
                        sub_cache[sub] = subtitle_layer(sub, size, a.font)
                    im = Image.alpha_composite(im.convert("RGBA"), sub_cache[sub]).convert("RGB")
                last_key, last_bytes = key, im.tobytes()
            enc.stdin.write(last_bytes)
        print(f"{p['id']} {dur / 1000:.1f}초", flush=True)
    enc.stdin.close()
    if enc.wait():
        print("ffmpeg 그림 인코딩 실패")
        return 1
    # 소리
    secs = f"{total / 1000:.3f}"
    if voices:
        inputs, filt, labels = [], [], []
        for k, (v, at) in enumerate(voices):
            inputs += ["-i", v]
            filt.append(f"[{k}]aresample=44100,aformat=channel_layouts=stereo,adelay={at}|{at}[a{k}]")
            labels.append(f"[a{k}]")
        fc = ";".join(filt) + ";" + "".join(labels) + f"amix=inputs={len(labels)}:normalize=0,apad,atrim=0:{secs}[o]"
        audio = os.path.join(tmp, "audio.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", fc, "-map", "[o]", "-ar", "44100", audio], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", silent, "-i", audio, "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                        "-shortest", "-movflags", "+faststart", out], check=True)
    else:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", silent, "-c", "copy", "-movflags", "+faststart", out], check=True)
    shutil.rmtree(tmp)
    print(f"{total / 1000:.1f}초, {len(plan)}칸 → {out}")
    if a.phone:
        phone = os.path.splitext(out)[0] + "-phone.mp4"
        short = min(size)
        scale = "scale=720:-2" if size[0] == short else "scale=-2:720"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", out, "-vf", scale, "-c:v", "libx264", "-b:v", "600k", "-maxrate", "800k",
                        "-bufsize", "1600k", "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", phone], check=True)
        print(f"휴대폰용 → {phone} ({os.path.getsize(phone) / 1e6:.1f}MB)")
    return 0


# ---------- main ----------

def main(argv=None):
    ap = argparse.ArgumentParser(description="칸 동작 그림 도구")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("check", help="panels.json 점검")
    s.add_argument("work")
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("draw", help="Codex로 동작 그림 그리기")
    s.add_argument("work")
    s.add_argument("--workers", type=int, default=3)
    s.add_argument("--only", help="이 칸만(쉼표)")
    s.add_argument("--redo", help="다시 그릴 그림 id:번호(쉼표). 전 그림은 rejected/로 옮김")
    s.add_argument("--model", help="codex exec -m 값(기본은 Codex 설정)")
    s.add_argument("--timeout", type=int, default=900)
    s.add_argument("--dry-run", action="store_true", help="요청문(fN.txt)만 쓴다")
    s.set_defaults(fn=cmd_draw)

    s = sub.add_parser("sheet", help="검수용 모아보기")
    s.add_argument("work")
    s.add_argument("--only")
    s.add_argument("--crop", help="바뀐 곳만 잘라 비교할 그림 id:번호(쉼표)")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_sheet)

    s = sub.add_parser("paste", help="다른 그림의 한 부분을 붙여 넣기")
    s.add_argument("work")
    s.add_argument("id")
    s.add_argument("n", type=int, help="고칠 그림 번호 1~4")
    s.add_argument("--box", required=True, help="x0,y0,x1,y1 (그림 픽셀)")
    s.add_argument("--from", dest="src", type=int, default=0, help="가져올 그림 번호(0=원본)")
    s.add_argument("--blur", type=float, default=4)
    s.set_defaults(fn=cmd_paste)

    s = sub.add_parser("export", help="재생 자료(out/live.json, webp)")
    s.add_argument("work")
    s.add_argument("--only")
    s.add_argument("--webp", help="webp를 쓸 폴더")
    s.add_argument("--quality", type=int, default=80)
    s.set_defaults(fn=cmd_export)

    s = sub.add_parser("video", help="영상으로 굽기")
    s.add_argument("work")
    s.add_argument("--only")
    s.add_argument("--size", default="1080x1920", help="WxH 또는 panel")
    s.add_argument("--fps", type=int, default=30)
    s.add_argument("--bg", choices=["blur", "black"], default="blur")
    s.add_argument("--gap", type=int, default=400, help="칸 끝에 더할 여유 ms")
    s.add_argument("--no-subs", dest="subs", action="store_false")
    s.add_argument("--font", default=FONT)
    s.add_argument("--crf", type=int, default=20)
    s.add_argument("--phone", action="store_true", help="휴대폰용 축소본도 만든다")
    s.add_argument("--out")
    s.set_defaults(fn=cmd_video)

    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
