"""Local test samples (clearly fake data, .example domains) for exercising the real adapters without external services.

Enabled only when the environment sets DISCOVERY_ALLOW_SAMPLES=1. The transport below answers the exact HTTP calls the
adapters make (Gemini generateContent, YouTube search / channels, company websites), so parsing, verification,
dedupe and the timeline run the same code as a real search.
"""
import asyncio
import json
import os
import httpx

SAMPLES = {
    "three_channels": "三渠道命中同一家企业（网页 + LinkedIn + YouTube）",
    "youtube_quota": "YouTube 配额不足、网页正常（重试 YouTube 第 2 次成功）",
    "zero": "三个渠道都成功但零结果",
    "slow_three_channels": "同「三渠道」，但 YouTube 慢 15 秒（用于演示重启后恢复）",
    "research_demo": "背调演示：Saigon Beam（初筛 85）、Hanoi Track Pro（84）、两家同名 Lumen Asia、展会目录与 YouTube",
}

SITES = {
    "www.saigonbeam.example": ("Saigon Beam Lighting | Commercial lighting distributor in Ho Chi Minh City",
                               "Saigon Beam Lighting JSC — distributor and installer of track spotlights and downlights for retail and hotels.",
                               "info@saigonbeam.example", "+84 28 3822 1100", "https://www.linkedin.com/company/saigon-beam-lighting",
                               "https://www.youtube.com/channel/UCsaigonbeam0000000000001"),
    "www.mekonglight.example": ("Mekong Light Pro - Lighting projects Vietnam",
                                "Mekong Light Pro — showroom and project contractor for architectural and commercial lighting in Can Tho and HCMC.",
                                "sales@mekonglight.example", "+84 292 3811 200", "https://www.linkedin.com/company/mekong-light-pro",
                                "https://www.youtube.com/channel/UCmekonglight00000000002"),
}


def _site_html(host: str) -> str:
    title, about, email, phone, li, yt = SITES[host]
    return (f"<html><head><title>{title}</title></head><body><h1>{title.split('|')[0]}</h1><p>{about}</p>"
            f"<p>Email: <a href='mailto:{email}'>{email}</a> · Tel: <a href='tel:{phone}'>{phone}</a></p>"
            f"<a href='/contact'>Contact</a><a href='{li}'>LinkedIn</a><a href='{yt}'>YouTube</a></body></html>")


def _gemini(items: list[dict], queries: list[str]) -> httpx.Response:
    text = "```json\n" + json.dumps(items, ensure_ascii=False) + "\n```"
    return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}, "groundingMetadata": {"webSearchQueries": queries}}],
                                     "usageMetadata": {"promptTokenCount": 0, "candidatesTokenCount": 0}})


def _yt_error_quota() -> httpx.Response:
    return httpx.Response(403, json={"error": {"code": 403, "message": "The request cannot be completed because you have exceeded your quota.",
                                               "errors": [{"reason": "quotaExceeded", "domain": "youtube.quota"}]}})


def _yt_video(vid: str, cid: str, title: str, ctitle: str) -> dict:
    return {"id": {"kind": "youtube#video", "videoId": vid}, "snippet": {"channelId": cid, "title": title, "channelTitle": ctitle, "description": title}}


def transport_for(sample: str, attempt: int = 1) -> httpx.MockTransport:
    if sample not in SAMPLES:
        raise ValueError(f"未知样例：{sample}")
    base = "slow_three_channels" if sample == "slow_three_channels" else sample
    company = "mekong" if base == "youtube_quota" else "saigon"

    async def handler(req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if base == "research_demo":
            from .rs_samples import discovery_gemini_items, discovery_youtube_items, gemini_json, site_response
            if host == "generativelanguage.googleapis.com":
                prompt = json.loads(req.content)["contents"][0]["parts"][0]["text"]
                return gemini_json(discovery_gemini_items(prompt), prompt.split("\n", 1)[0].replace("Use Google Search: ", ""))
            if host == "www.googleapis.com" and path.endswith("/search"):
                return httpx.Response(200, json={"items": discovery_youtube_items()})
            if host == "www.googleapis.com" and path.endswith("/channels"):
                return httpx.Response(200, json={"items": [{"id": "UCsaigonbeam0000000000001", "snippet": {"title": "Saigon Beam Lighting", "description": "Official channel. https://www.saigonbeam.example"}}]})
            return site_response(host, path) or httpx.Response(404, text="not found")
        if host == "generativelanguage.googleapis.com":
            prompt = json.loads(req.content)["contents"][0]["parts"][0]["text"]
            q = prompt.split("\n", 1)[0].replace("Use Google Search: ", "")
            if base == "zero":
                return _gemini([], [q])
            if "linkedin.com/company" in prompt:
                if company == "saigon":
                    return _gemini([
                        {"name": "Saigon Beam Lighting", "linkedin_url": "https://www.linkedin.com/company/saigon-beam-lighting", "website": "https://www.saigonbeam.example", "summary": "Commercial lighting distributor, HCMC"},
                        {"name": "Delta Light Asia", "linkedin_url": "https://www.linkedin.com/company/delta-light-asia", "website": "", "summary": "Lighting trading company"},
                    ], [q])
                return _gemini([{"name": "Mekong Light Pro", "linkedin_url": "https://www.linkedin.com/company/mekong-light-pro", "website": "https://www.mekonglight.example", "summary": "Lighting projects"}], [q])
            if company == "saigon":
                return _gemini([
                    {"name": "Saigon Beam Lighting", "website": "https://www.saigonbeam.example", "source_url": "https://www.saigonbeam.example", "summary": "Track spotlight distributor in HCMC"},
                    {"name": "Track lights on Shopee", "website": "https://shopee.vn/den-ray", "source_url": "https://shopee.vn/den-ray", "summary": "Marketplace listing"},
                ], [q, q.replace("track spotlight", "đèn ray")])
            return _gemini([{"name": "Mekong Light Pro", "website": "https://www.mekonglight.example", "source_url": "https://www.mekonglight.example", "summary": "Showroom and contractor"}], [q])
        if host == "www.googleapis.com" and path.endswith("/search"):
            if sample == "slow_three_channels":
                await asyncio.sleep(15)
            if base == "zero":
                return httpx.Response(200, json={"items": []})
            if base == "youtube_quota" and attempt < 2:
                return _yt_error_quota()
            if company == "saigon":
                return httpx.Response(200, json={"items": [
                    _yt_video("sbVid000001", "UCsaigonbeam0000000000001", "Saigon Beam Lighting – hotel lobby track lighting project", "Saigon Beam Lighting"),
                    _yt_video("vlogHCM0001", "UCvlogger00000000000000x9", "Ho Chi Minh City lighting street walk 4K", "City Walks VN"),
                ]})
            return httpx.Response(200, json={"items": [_yt_video("mkVid000001", "UCmekonglight00000000002", "Mekong Light Pro showroom tour", "Mekong Light Pro")]})
        if host == "www.googleapis.com" and path.endswith("/channels"):
            desc = {
                "UCsaigonbeam0000000000001": "Official channel of Saigon Beam Lighting. Website: https://www.saigonbeam.example",
                "UCmekonglight00000000002": "Mekong Light Pro – projects & showroom. https://www.mekonglight.example",
                "UCvlogger00000000000000x9": "Walking videos around Vietnam. Instagram: https://instagram.com/citywalksvn",
            }
            ids = req.url.params.get("id", "").split(",")
            titles = {"UCsaigonbeam0000000000001": "Saigon Beam Lighting", "UCmekonglight00000000002": "Mekong Light Pro", "UCvlogger00000000000000x9": "City Walks VN"}
            return httpx.Response(200, json={"items": [{"id": i, "snippet": {"title": titles.get(i, i), "description": desc.get(i, ""), "country": "VN" if "vlogger" in i else ""}} for i in ids if i]})
        if host in SITES:
            return httpx.Response(200, html=_site_html(host), headers={"content-type": "text/html"})
        return httpx.Response(404, text="not found")

    return httpx.MockTransport(handler)


def samples_enabled() -> bool:
    return os.environ.get("DISCOVERY_ALLOW_SAMPLES") == "1"
