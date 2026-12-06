#!/usr/bin/env python3
"""Capture acceptance screenshots of the LOCAL stack with headless Chromium (Chrome DevTools Protocol).

  python3 dev/screenshots.py OUT_DIR "name=#agent/run/3" "name2=#agent/timeline" ...
Logs in with the local admin account, stores the token in localStorage, then opens each hash and saves a PNG.
"""
import asyncio, base64, json, os, subprocess, sys, tempfile, time, urllib.request
import websockets

BASE = os.environ.get("BASE", "http://127.0.0.1:8100")
CHROME = os.environ.get("CHROME", "/usr/bin/chromium")


async def main(out: str, shots: list[str]) -> None:
    tok = json.loads(urllib.request.urlopen(urllib.request.Request(BASE + "/api/v1/auth/login", data=json.dumps({"username": os.environ.get("SHOT_USER", "admin"), "password": os.environ.get("SHOT_PASSWORD", "local-admin")}).encode(), headers={"content-type": "application/json"})).read())["token"]
    prof = tempfile.mkdtemp()
    proc = subprocess.Popen([CHROME, "--headless=new", "--remote-debugging-port=9333", f"--user-data-dir={prof}", "--window-size=1440,900", "--hide-scrollbars", "--no-sandbox", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                tabs = json.loads(urllib.request.urlopen("http://127.0.0.1:9333/json").read())
                if tabs:
                    break
            except Exception:
                time.sleep(0.2)
        ws_url = [t for t in tabs if t.get("type") == "page"][0]["webSocketDebuggerUrl"]
        async with websockets.connect(ws_url, max_size=None) as ws:
            n = 0

            async def cdp(method: str, **params):
                nonlocal n
                n += 1
                await ws.send(json.dumps({"id": n, "method": method, "params": params}))
                while True:
                    msg = json.loads(await ws.recv())
                    if msg.get("id") == n:
                        return msg.get("result", {})
            await cdp("Emulation.setDeviceMetricsOverride", width=1440, height=900, deviceScaleFactor=1, mobile=False)
            await cdp("Page.navigate", url=BASE + "/")
            await asyncio.sleep(1.5)
            await cdp("Runtime.evaluate", expression=f"localStorage.setItem('sl_jwt',{json.dumps(tok)});localStorage.setItem('sl_theme','dark');localStorage.removeItem('sl_lang')")
            os.makedirs(out, exist_ok=True)
            for spec in shots:
                name, target = spec.split("=", 1)
                js = ""
                if "|" in target:
                    target, js = target.split("|", 1)
                await cdp("Page.navigate", url=f"{BASE}/?shot={name}{target if target.startswith('#') else ''}")  # 带查询串，保证每张都重新加载
                await asyncio.sleep(3.5)
                if js:
                    await cdp("Runtime.evaluate", expression=f"(async()=>{{{js}}})()", awaitPromise=True)
                    await asyncio.sleep(1.8)
                img = await cdp("Page.captureScreenshot", format="png")
                path = os.path.join(out, name + ".png")
                with open(path, "wb") as f:
                    f.write(base64.b64decode(img["data"]))
                print("saved", path)
    finally:
        proc.terminate()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2:]))
