# 디바인 기록 자동 갱신 (GitHub Actions에서 5분마다 실행)
# 디스코드 SenZ V2 알림을 읽어서 state.json을 고쳐요. 방송용 bot.py와 같은 읽기 방식이에요.
# 봇 토큰은 GitHub Secrets의 DISCORD_TOKEN에서만 읽어요. 이 파일에는 토큰이 없어요.
import json, os, re, time, urllib.request, urllib.error

API = "https://discord.com/api/v10"
TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
HERE = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(HERE, "state.json")


def get(path):
    for _ in range(5):
        req = urllib.request.Request(API + path, headers={
            "Authorization": "Bot " + TOKEN,
            "User-Agent": "WowChimpDivine (https://github.com, 1.0)"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                try:
                    wait = float(json.loads(e.read().decode()).get("retry_after", 2))
                except Exception:
                    wait = 2
                time.sleep(wait + 0.5)
                continue
            if e.code in (401,):
                raise SystemExit("[오류] 봇 토큰이 틀렸어요. GitHub Secrets의 DISCORD_TOKEN을 확인해 주세요.")
            return None  # 403(권한 없음) 등은 그 채널만 건너뜀
        except Exception:
            time.sleep(2)
    return None


try:
    state = json.load(open(STATE_FILE, encoding="utf-8"))
except Exception:
    state = {}
for k in ("divine", "events", "icons"):
    state.setdefault(k, {})

TS = re.compile(r"<t:(\d+)(?::\w)?>")
EMOJI = re.compile(r"<a?:\w+:\d+>")
EMOJI_ID = re.compile(r"<(a?):\w+:(\d+)>")


def clean_name(s):
    s = EMOJI.sub("", s)
    s = re.sub(r"[^A-Za-z0-9' \-]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def set_time(cat, name, ts):
    if not name:
        return False
    if ts > state[cat].get(name, 0):
        state[cat][name] = ts
        return True
    return False


def walk(o, texts, pics, key=""):
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, str):
                if k in ("content", "title", "description", "name", "value", "text", "label"):
                    texts.append(v)
                elif k in ("url", "proxy_url") and key in ("thumbnail", "image", "media"):
                    pics.append(v)
            else:
                walk(v, texts, pics, k)
    elif isinstance(o, list):
        for v in o:
            walk(v, texts, pics, key)


def parse_raw(d):
    au = d.get("author") or {}
    if not au.get("bot") or "senz" not in ((au.get("username") or "") + (au.get("global_name") or "")).lower():
        return False
    texts, pics = [], []
    walk({k: d.get(k) for k in ("content", "embeds", "components")}, texts, pics)
    lines = "\n".join(texts).replace("**", "").splitlines()
    changed, cat = False, None
    for line in lines:
        low = line.lower()
        if "last seen" in low:
            cat = "divine" if "divine" in low else ("events" if "event" in low else None)
            continue
        m = TS.search(line)
        if cat and m and "—" in line:
            name = clean_name(TS.sub("", line).split("—")[0])
            changed |= set_time(cat, name, int(m.group(1)))
    full = "\n".join(lines)
    ts = int(time.time())
    try:
        ts = int(((int(d["id"]) >> 22) + 1420070400000) / 1000)
    except Exception:
        pass
    for part in re.split(r"(?i)(?=\b\w+ Egg Spawned)", full):
        mm = re.match(r"(?i)(\w+) Egg Spawned", part)
        if not mm:
            continue
        eg = re.search(r"Egg:\s*([^\n]+)", part)
        if mm.group(1).lower() == "divine" and eg:
            changed |= set_time("divine", clean_name(eg.group(1)), ts)
    return changed


def main():
    if not TOKEN:
        raise SystemExit("[오류] DISCORD_TOKEN이 없어요. GitHub Secrets에 넣어 주세요.")
    guilds = get("/users/@me/guilds") or []
    changed, read = False, 0
    for g in guilds:
        for ch in get(f"/guilds/{g['id']}/channels") or []:
            if ch.get("type") not in (0, 5):  # 글 채널, 공지 채널
                continue
            msgs = get(f"/channels/{ch['id']}/messages?limit=50")
            if not msgs:
                continue
            read += 1
            for d in msgs:
                try:
                    changed |= parse_raw(d)
                except Exception as e:
                    print("[읽기 오류 건너뜀]", e)
    print(f"서버 {len(guilds)}개, 읽은 채널 {read}개, 바뀜: {changed}")
    if changed:
        state["updated"] = int(time.time())
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False)


main()
