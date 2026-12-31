# 우와침팬지 디바인 알람 서버 (Render 무료 서버에서 24시간 실행)
# SenZ V2 디스코드 알림을 실시간으로 듣다가 디바인 알이 뜨면
#  - 시청자 웹 앱(OneSignal) 구독자 전체
#  - 사장님 ntfy 앱
# 으로 바로 알람을 보냄. 비밀값은 Render 환경 변수에만 넣음(코드에 없음).
import os, re, json, time, asyncio
import aiohttp
import discord
from aiohttp import web

TOKEN = os.environ.get("DISCORD_TOKEN", "").strip()
OS_APP = os.environ.get("ONESIGNAL_APP_ID", "0aacbb4a-cd93-4f06-9c07-fec6053760b0").strip()
OS_KEY = os.environ.get("ONESIGNAL_KEY", "").strip()
NTFY = os.environ.get("NTFY_TOPIC", "").strip()
PORT = int(os.environ.get("PORT", "10000"))
APP_URL = "https://kimchimpanzee.github.io/wowchimp/app/"
MAX_AGE = 900  # 15분 넘은 알림은 보내지 않음
STARTUP_AGE = 180  # 서버가 다시 켜질 때는 3분 안에 뜬 디바인만 다시 확인 (같은 알람 두 번 방지)

KO = {"Unicorn": "유니콘", "Kitsune": "키츠네", "Nightflame": "나이트플레임", "World Burner": "월드버너",
      "ArchAngel": "천사", "Royal Skywhale": "고래", "Obsidian Rex": "옵시디언 렉스", "Prismare": "프리즈머",
      "The Abominable": "어보미너블", "Fractal Frost": "프랙탈 서리", "Krampus Skywhale": "크람푸스 고래"}

EMOJI = re.compile(r"<a?:\w+:\d+>")
status = {"started": int(time.time()), "connected": False, "last_alarm": None, "sent": 0}
sent_keys = {}  # 같은 알림 두 번 방지 (메시지ID+알)


def clean_name(s):
    s = EMOJI.sub("", s)
    s = re.sub(r"[^A-Za-z0-9' \-]", " ", s)
    s = re.sub(r"\b\d{6,}\b", " ", s)
    s = re.sub(r"(?i)^\s*egg\b", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def walk(o, texts):
    if isinstance(o, dict):
        for k, v in o.items():
            if isinstance(v, str):
                if k in ("content", "title", "description", "name", "value", "text", "label"):
                    texts.append(v)
            else:
                walk(v, texts)
    elif isinstance(o, list):
        for v in o:
            walk(v, texts)


def divines_in(d):
    """원본 메시지에서 새로 뜬 디바인 알 이름 목록"""
    au = d.get("author") or {}
    if not au.get("bot") or "senz" not in ((au.get("username") or "") + (au.get("global_name") or "")).lower():
        return []
    texts = []
    walk({k: d.get(k) for k in ("content", "embeds", "components")}, texts)
    full = "\n".join(texts).replace("**", "")
    out = []
    for part in re.split(r"(?i)(?=\b\w+ Egg Spawned)", full):
        mm = re.match(r"(?i)(\w+) Egg Spawned", part)
        eg = re.search(r"Egg:\s*([^\n]+)", part)
        if mm and eg and mm.group(1).lower() == "divine":
            n = clean_name(eg.group(1))
            if n and n not in out:
                out.append(n)
    return out


async def send(session, egg, msg_id, ts):
    key = f"{msg_id}-{egg}"
    if key in sent_keys:
        return
    sent_keys[key] = time.time()
    for k in [k for k, t in sent_keys.items() if time.time() - t > 86400]:
        sent_keys.pop(k, None)
    name = KO.get(egg, egg)
    lag = round(time.time() - ts, 1)
    jobs = []
    if OS_KEY:
        body = {"app_id": OS_APP, "target_channel": "push", "included_segments": ["Total Users"],
                "headings": {"en": "DIVINE " + egg, "ko": "🥚 디바인 알 등장!"},
                "contents": {"en": name + " divine egg spawned!", "ko": name + " 디바인 알이 떴어요!"},
                "web_url": APP_URL, "ttl": 1800}
        jobs.append(session.post("https://api.onesignal.com/notifications?c=push", json=body,
                                 headers={"Authorization": "Key " + OS_KEY}))
    if NTFY:
        jobs.append(session.post("https://ntfy.sh/" + NTFY, data=(name + " 디바인 알이 떴어요!").encode("utf-8"),
                                 headers={"Title": "DIVINE " + egg, "Priority": "5", "Tags": "egg,rotating_light"}))
    for j in jobs:
        try:
            async with j as r:
                body = (await r.text())[:300]
                print(f"[알람] {name} → {r.url.host} {r.status} (디스코드 알림 후 {lag}초) {body}", flush=True)
                status.setdefault("results", {})[r.url.host] = {"status": r.status, "reply": body[:200], "at": int(time.time())}
        except Exception as e:
            print("[알람 실패]", e, flush=True)
    status["last_alarm"] = {"egg": egg, "name": name, "discord_ts": ts, "sent_ts": int(time.time()), "lag_sec": lag}
    status["sent"] += 1


intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)
http_session = None


async def handle(d, max_age=MAX_AGE):
    try:
        ts = int(((int(d["id"]) >> 22) + 1420070400000) / 1000)
    except Exception:
        ts = int(time.time())
    if time.time() - ts > max_age:
        return
    for egg in divines_in(d):
        await send(http_session, egg, d.get("id"), ts)


@client.event
async def on_ready():
    status["connected"] = True
    print(f"[연결됨] {client.user}", flush=True)
    # 재시작 직후: 최근 15분 안에 뜬 디바인은 놓치지 않게 한 번 확인
    for g in client.guilds:
        for ch in g.text_channels:
            p = ch.permissions_for(g.me)
            if not (p.view_channel and p.read_message_history):
                continue
            try:
                batch = await asyncio.wait_for(client.http.logs_from(ch.id, 30), 15)
            except Exception:
                continue
            for d in batch:
                await handle(d, STARTUP_AGE)


@client.event
async def on_resumed():
    status["connected"] = True


@client.event
async def on_disconnect():
    status["connected"] = False


@client.event
async def on_message(m):
    if not m.author.bot:
        return
    try:
        d = await client.http.get_message(m.channel.id, m.id)
        await handle(d)
    except Exception as e:
        print("[읽기 오류]", e, flush=True)


async def health(req):
    return web.json_response({"ok": True, **status, "uptime_min": int((time.time() - status["started"]) / 60)})


last_check = {"t": 0}


async def check(req):
    """아무에게도 안 가는 점검용 요청: 같은 그룹을 넣고 빼서 받는 사람 0명. OneSignal이 설정을 받아 주는지만 확인."""
    if time.time() - last_check["t"] < 60:
        return web.json_response({"wait": "1분에 한 번만 돼요"})
    last_check["t"] = time.time()
    if not OS_KEY:
        return web.json_response({"onesignal": "키 없음"})
    body = {"app_id": OS_APP, "target_channel": "push", "included_segments": ["Total Users"],
            "excluded_segments": ["Total Users"], "contents": {"en": "check"}}
    async with http_session.post("https://api.onesignal.com/notifications?c=push", json=body,
                                 headers={"Authorization": "Key " + OS_KEY}) as r:
        return web.json_response({"onesignal_status": r.status, "reply": (await r.text())[:300]})


async def main():
    global http_session
    http_session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
    app = web.Application()
    app.router.add_get("/", health)
    app.router.add_get("/health", health)
    app.router.add_get("/check", check)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()
    print(f"[서버 시작] 포트 {PORT}", flush=True)
    if not TOKEN:
        print("DISCORD_TOKEN 이 비어 있어요", flush=True)
        while True:
            await asyncio.sleep(3600)
    await client.start(TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
