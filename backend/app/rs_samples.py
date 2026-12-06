"""Local research test data (fake companies on .example domains; enabled only with DISCOVERY_ALLOW_SAMPLES=1).

Built so the v1 rules give known results:
  Saigon Beam Lighting (saigonbeam.example)  -> 85: own-site distributor 30 + track/downlight/magnetic 25
                                                 + showroom opened Mar 2025 (12-24 months) 15 + Vietnam, no coverage claim 15
  Hanoi Track Pro (hanoitrack.example)       -> 84: distributor 30 + track/downlight 19 + showroom Jun 2025 15 + Vietnam nationwide 20
  Lumen Asia (two different companies, same name): lumenasia.example (Vietnam, retail) and lumenasia-my.example (Malaysia)
The trade-show directory lists Saigon Beam at District 7 while its own site says District 1 (address conflict), repeats the
showroom announcement (a repost: one independent source), and its projects page re-publishes a 2023 project in 2026.
"""
import asyncio
import json
import httpx

NAV = "<nav><a href='/about'>About</a> <a href='/products'>Products</a> <a href='/projects'>Projects</a> <a href='/news'>News</a> <a href='/contact'>Contact</a></nav>"
SITES: dict[str, dict[str, tuple[str, str, str]]] = {
    "www.saigonbeam.example": {
        "/": ("Saigon Beam Lighting JSC", "Saigon Beam Lighting JSC is an authorized distributor of commercial lighting in Ho Chi Minh City. "
              "We supply track lights, downlights and magnetic track systems for retail and hospitality. "
              "In March 2025 we opened our new showroom at 12 Nguyen Hue Street, District 1, Ho Chi Minh City. Tel: +84 28 3822 1100. "
              "LinkedIn: https://www.linkedin.com/company/saigon-beam-lighting", ""),
        "/about": ("About Saigon Beam Lighting", "Founded in 2012, Saigon Beam Lighting JSC distributes European and Asian lighting brands including Lumeo and "
                   "BrightLine. Our team serves hotels, retail chains and offices. Head office and showroom: 12 Nguyen Hue Street, District 1, Ho Chi Minh City.", ""),
        "/products": ("Products", "Track lights 10W–40W with anti-glare optics. Recessed downlights for offices. 48V magnetic track systems for showrooms.", ""),
        "/projects": ("Projects", "Riverside Mall lighting project completed in 2023: 1,200 track spotlights for the retail atrium. Published October 2026.", "2026-10-02"),
        "/news": ("News", "In March 2025 we opened our new showroom at 12 Nguyen Hue Street, District 1, Ho Chi Minh City.", "2025-03-20"),
        "/contact": ("Contact", "Email: info@saigonbeam.example · Tel: +84 28 3822 1100 · 12 Nguyen Hue Street, District 1, Ho Chi Minh City.", ""),
    },
    "www.hanoitrack.example": {
        "/": ("Hanoi Track Pro", "Hanoi Track Pro is a lighting distributor serving commercial projects across Vietnam. We supply track lights and downlights. "
              "We opened our new showroom in June 2025 at 45 Kim Ma Street, Ba Dinh, Hanoi. Tel: +84 24 3771 2200.", ""),
        "/contact": ("Contact", "sales@hanoitrack.example · +84 24 3771 2200 · 45 Kim Ma Street, Ba Dinh, Hanoi.", ""),
    },
    "www.lumenasia.example": {
        "/": ("Lumen Asia", "Lumen Asia is a lighting retail store in Da Nang selling LED bulbs and lamps for homes. Tel: +84 236 3888 123.", ""),
    },
    "www.lumenasia-my.example": {
        "/": ("Lumen Asia Sdn Bhd", "Lumen Asia Sdn Bhd is a lighting installation contractor in Kuala Lumpur for offices and malls. "
              "We deliver commercial lighting projects in Malaysia. Tel: +60 3 2141 5566.", ""),
    },
    "www.vietnamlightexpo.example": {
        "/exhibitors-2026": ("Vietnam Lighting Expo 2026 – Exhibitor list", "Vietnam Lighting Expo, 14–16 May 2026, SECC Ho Chi Minh City. Exhibitor list: "
                             "Saigon Beam Lighting JSC — Booth B12 — Address: 88 Nguyen Van Linh Road, District 7, Ho Chi Minh City — www.saigonbeam.example. "
                             "Company news: In March 2025 we opened our new showroom at 12 Nguyen Hue Street, District 1, Ho Chi Minh City. "
                             "Hanoi Track Pro — Booth C03 — www.hanoitrack.example.", "2026-04-10"),
    },
}
DIRECTORY_URLS = ["https://www.vietnamlightexpo.example/exhibitors-2026"]


def site_response(host: str, path: str) -> httpx.Response | None:
    site = SITES.get(host) or SITES.get("www." + host)
    if site is None:
        return None
    page = site.get(path.rstrip("/") or "/") or site.get("/")
    if page is None:
        return httpx.Response(404, text="not found")
    title, text, published = page
    meta = f"<meta property='article:published_time' content='{published}'>" if published else ""
    return httpx.Response(200, headers={"content-type": "text/html"},
                          html=f"<html><head><title>{title}</title>{meta}</head><body>{NAV}<h1>{title}</h1><p>{text}</p></body></html>")


def research_transport(slow_directory: bool = False) -> httpx.MockTransport:
    async def handler(req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if host == "www.googleapis.com" and path.endswith("/search"):
            qtext = req.url.params.get("q", "").lower()
            items = []
            if "saigon beam" in qtext:
                items.append({"id": {"kind": "youtube#video", "videoId": "sbVid000002"},
                              "snippet": {"channelId": "UCsaigonbeam0000000000001", "title": "Saigon Beam Lighting showroom tour 2025", "channelTitle": "Saigon Beam Lighting",
                                          "description": "Tour of our new District 1 showroom with magnetic track systems. www.saigonbeam.example", "publishedAt": "2025-04-02T03:00:00Z"}})
            return httpx.Response(200, json={"items": items})
        if host == "www.vietnamlightexpo.example" and slow_directory:
            await asyncio.sleep(15)
        resp = site_response(host, path)
        return resp or httpx.Response(404, text="not found")

    return httpx.MockTransport(handler)


def discovery_gemini_items(prompt: str) -> list[dict]:
    """What the web channel 'finds' for the research_demo sample."""
    if "linkedin.com/company" in prompt:
        return []
    return [
        {"name": "Saigon Beam Lighting", "website": "https://www.saigonbeam.example", "source_url": "https://www.saigonbeam.example", "summary": "Commercial lighting distributor"},
        {"name": "Saigon Beam Lighting JSC", "website": "https://www.saigonbeam.example", "source_url": "https://www.vietnamlightexpo.example/exhibitors-2026", "source_type": "trade_show", "summary": "Exhibitor, Vietnam Lighting Expo"},
        {"name": "Hanoi Track Pro", "website": "https://www.hanoitrack.example", "source_url": "https://www.hanoitrack.example", "summary": "Lighting distributor"},
        {"name": "Lumen Asia", "website": "https://www.lumenasia.example", "source_url": "https://www.lumenasia.example", "summary": "Lighting shop"},
        {"name": "Lumen Asia", "website": "https://www.lumenasia-my.example", "source_url": "https://www.lumenasia-my.example", "summary": "Lighting contractor"},
    ]


def discovery_youtube_items() -> list[dict]:
    return [{"id": {"kind": "youtube#video", "videoId": "sbVid000001"},
             "snippet": {"channelId": "UCsaigonbeam0000000000001", "title": "Saigon Beam Lighting – hotel lobby track lighting", "channelTitle": "Saigon Beam Lighting",
                         "description": "Hotel lobby lighting by Saigon Beam Lighting."}}]


def gemini_json(items: list[dict], q: str) -> httpx.Response:
    text = "```json\n" + json.dumps(items, ensure_ascii=False) + "\n```"
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}, "groundingMetadata": {"webSearchQueries": [q]}}]})
