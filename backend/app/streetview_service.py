"""Google Maps Places (New) + Street View Static + Maps Static integration for customer due-diligence."""
from datetime import datetime, timezone
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote_plus
import httpx
from PIL import Image
from .config import settings
from .crawler import normalize_domain
from .db import pool
from .dossier_pdf import generate_lead_dossier_pdf
from .events import emit_event


def get_google_maps_key() -> str:
    try:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT api_key FROM discovery_credentials WHERE channel = 'google_maps'")
                row = cur.fetchone()
        if row and row.get("api_key"):
            return str(row["api_key"]).strip()
    except Exception:
        pass
    return os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()


def bearing_deg(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute forward azimuth in degrees [0, 360) from Street View camera to target building."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dlam = math.radians(lng2 - lng1)
    y = math.sin(dlam) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(dlam)
    return (math.degrees(math.atan2(y, x)) + 360.0) % 360.0


def _save_jpeg(raw_bytes: bytes, dest: Path) -> bool:
    if not raw_bytes or len(raw_bytes) < 3500:
        return False
    try:
        with Image.open(BytesIO(raw_bytes)) as img:
            rgb = img.convert("RGB")
            if rgb.width > 800:
                h = max(1, int(rgb.height * 800 / rgb.width))
                rgb = rgb.resize((800, h), Image.Resampling.LANCZOS)
            buf = BytesIO()
            rgb.save(buf, format="JPEG", quality=82, optimize=True)
            data = buf.getvalue()
        if len(data) < 3500:
            return False
        dest.write_bytes(data)
        return True
    except Exception:
        return False


def _pick_best_place(places: list[dict[str, Any]], domain: str, name: str = "") -> dict[str, Any]:
    dom = normalize_domain(domain or "").removeprefix("www.")
    chosen = places[0]
    if dom:
        for p in places:
            w = normalize_domain(p.get("websiteUri") or "").removeprefix("www.")
            if w and (w == dom or dom in w or w in dom):
                chosen = p
                break
    toks = [w for w in re.findall(r"[a-z0-9]{3,}", (name or "").lower()) if w not in ("lighting", "light", "led", "company", "ltd", "pte", "sdn", "bhd", "jsc")]
    b_cnt = 0
    for p in places:
        w = normalize_domain(p.get("websiteUri") or "").removeprefix("www.")
        pnm = ((p.get("displayName") or {}).get("text") or "").lower()
        if (dom and w and (w == dom or dom in w or w in dom)) or (toks and any(t in pnm for t in toks)):
            b_cnt += 1
    chosen["_branch_count"] = max(1, b_cnt)
    return chosen


async def _search_place(client: httpx.AsyncClient, key: str, lead: dict[str, Any], address: str) -> tuple[dict[str, Any] | None, str]:
    name = str(lead.get("name") or "").strip()
    city = str(lead.get("city") or "").strip()
    country = str(lead.get("country") or "").strip()
    domain = str(lead.get("domain") or "").strip()
    queries = [q for q in dict.fromkeys([
        " ".join(x for x in (name, city, country) if x),
        " ".join(x for x in (name, address) if x) if address else "",
        " ".join(x for x in (address, country) if x) if address else "",
        " ".join(x for x in (name, country) if x) if country else "",
    ]) if q]
    headers = {
        "X-Goog-Api-Key": key,
        "Content-Type": "application/json",
        "X-Goog-FieldMask": (
            "places.id,places.displayName,places.formattedAddress,places.location,"
            "places.googleMapsUri,places.rating,places.userRatingCount,places.businessStatus,"
            "places.photos,places.websiteUri,places.reviews,places.regularOpeningHours.weekdayDescriptions"
        ),
    }
    last_err = ""
    for qtext in queries:
        try:
            r = await client.post("https://places.googleapis.com/v1/places:searchText", headers=headers, json={"textQuery": qtext, "maxResultCount": 5})
            if r.status_code >= 400:
                try:
                    msg = (r.json().get("error") or {}).get("message") or f"HTTP {r.status_code}"
                except Exception:
                    msg = f"HTTP {r.status_code}"
                last_err = f"Places API ({r.status_code}): {str(msg)[:150]}"
                if r.status_code in (401, 403):
                    return None, last_err
                continue
            places = r.json().get("places") or []
            if places:
                return _pick_best_place(places, domain, name), ""
        except Exception as exc:
            last_err = f"Places request error: {str(exc)[:140]}"
    return None, last_err


async def fetch_lead_streetview(lead: dict[str, Any], address: str, img_dir: Path) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    key = get_google_maps_key()
    base: dict[str, Any] = {
        "status": "no_key", "place_name": "", "formatted_address": address or "",
        "rating": None, "user_rating_count": 0, "business_status": "",
        "lat": None, "lng": None, "maps_url": "", "streetview_url": "",
        "pano_date": "", "photos": [], "fetched_at": now, "error": "",
    }
    if not key:
        q = quote_plus(" ".join(x for x in (lead.get("name"), lead.get("city"), lead.get("country")) if x))
        if q:
            base["maps_url"] = f"https://www.google.com/maps/search/?api=1&query={q}"
        return base

    img_dir.mkdir(parents=True, exist_ok=True)
    for old in img_dir.iterdir():
        if re.fullmatch(r"(?:sv|gp|gm)\d+\.jpg", old.name):
            old.unlink(missing_ok=True)

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
        place, perr = await _search_place(client, key, lead, address)
        if not place:
            base["status"] = "error" if perr else "not_found"
            base["error"] = perr or "Google Places 未匹配到该企业地址"
            q = quote_plus(" ".join(x for x in (lead.get("name"), lead.get("city"), lead.get("country")) if x))
            if q:
                base["maps_url"] = f"https://www.google.com/maps/search/?api=1&query={q}"
            return base

        loc = place.get("location") or {}
        lat, lng = loc.get("latitude"), loc.get("longitude")
        if lat is None or lng is None:
            base["status"] = "not_found"
            base["error"] = "Places 返回结果缺少经纬度"
            return base

        revs = []
        for rv in (place.get("reviews") or [])[:3]:
            txt = ((rv.get("text") or {}).get("text") or (rv.get("originalText") or {}).get("text") or "").strip()
            if txt or rv.get("rating") is not None:
                revs.append({
                    "author": str(((rv.get("authorAttribution") or {}).get("displayName")) or "Google 用户")[:40],
                    "rating": rv.get("rating"),
                    "relative_time": str(rv.get("relativePublishTimeDescription") or "")[:30],
                    "text": re.sub(r"\s+", " ", txt)[:200],
                })
        hrs = [str(h) for h in ((place.get("regularOpeningHours") or {}).get("weekdayDescriptions") or [])[:7]]
        lat_f, lng_f = float(lat), float(lng)
        base.update({
            "status": "ok",
            "place_name": (place.get("displayName") or {}).get("text") or str(lead.get("name") or ""),
            "formatted_address": place.get("formattedAddress") or address or "",
            "rating": place.get("rating"),
            "user_rating_count": int(place.get("userRatingCount") or 0),
            "business_status": str(place.get("businessStatus") or ""),
            "branch_count": int(place.get("_branch_count") or 1),
            "opening_hours": hrs,
            "reviews": revs,
            "lat": round(lat_f, 6), "lng": round(lng_f, 6),
            "maps_url": place.get("googleMapsUri") or f"https://www.google.com/maps/search/?api=1&query={lat_f},{lng_f}",
            "streetview_url": f"https://www.google.com/maps/@?api=1&map_action=pano&viewpoint={lat_f},{lng_f}",
        })

        photos: list[dict[str, str]] = []
        meta: dict[str, Any] = {}
        for params in (
            {"location": f"{lat_f},{lng_f}", "radius": 120, "source": "outdoor", "key": key},
            {"location": f"{lat_f},{lng_f}", "radius": 180, "key": key},
        ):
            try:
                mr = await client.get("https://maps.googleapis.com/maps/api/streetview/metadata", params=params)
                mj = mr.json()
                if mj.get("status") == "OK" and mj.get("pano_id"):
                    meta = mj
                    break
            except Exception:
                pass

        if meta.get("pano_id"):
            pano_id = str(meta["pano_id"])
            pano_date = str(meta.get("date") or "")
            base["pano_date"] = pano_date
            cam = meta.get("location") or {}
            cam_lat, cam_lng = float(cam.get("lat", lat_f)), float(cam.get("lng", lng_f))
            moved = abs(cam_lat - lat_f) > 1.5e-5 or abs(cam_lng - lng_f) > 1.5e-5
            hdg = bearing_deg(cam_lat, cam_lng, lat_f, lng_f) if moved else 0.0
            for idx, (h_off, pitch, fov, lbl) in enumerate(
                ((0.0, 5, 85, "街景 · 正对门面"), (45.0, 3, 105, "街景 · 周边街区")), 1
            ):
                sp = {
                    "size": "640x400", "pano": pano_id, "heading": round((hdg + h_off) % 360.0, 1),
                    "pitch": pitch, "fov": fov, "return_error_code": "true", "key": key,
                }
                try:
                    sr = await client.get("https://maps.googleapis.com/maps/api/streetview", params=sp)
                    fname = f"sv{idx}.jpg"
                    if sr.status_code == 200 and _save_jpeg(sr.content, img_dir / fname):
                        photos.append({"file": fname, "kind": "streetview", "label": lbl, "date": pano_date})
                    elif sr.status_code >= 400 and not base["error"]:
                        base["error"] = f"Street View HTTP {sr.status_code}"
                except Exception as exc:
                    if not base["error"]:
                        base["error"] = str(exc)[:120]

        for idx, p in enumerate((place.get("photos") or [])[:2], 1):
            pname = p.get("name")
            if not pname:
                continue
            try:
                pr = await client.get(f"https://places.googleapis.com/v1/{pname}/media", params={"maxWidthPx": 800, "key": key})
                fname = f"gp{idx}.jpg"
                if pr.status_code == 200 and _save_jpeg(pr.content, img_dir / fname):
                    photos.append({"file": fname, "kind": "place", "label": f"Google 商家实拍 #{idx}", "date": ""})
            except Exception:
                pass

        if not any(x["kind"] == "streetview" for x in photos):
            mp = {"center": f"{lat_f},{lng_f}", "zoom": 16, "size": "640x400", "maptype": "hybrid", "markers": f"color:red|{lat_f},{lng_f}", "key": key}
            try:
                mr = await client.get("https://maps.googleapis.com/maps/api/staticmap", params=mp)
                if mr.status_code == 200 and _save_jpeg(mr.content, img_dir / "gm1.jpg"):
                    photos.append({"file": "gm1.jpg", "kind": "map", "label": "Google 卫星定位图", "date": ""})
            except Exception:
                pass

        base["photos"] = photos
    return base


async def refresh_lead_streetview(lead_id: int) -> dict[str, Any]:
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM crm_leads WHERE id = %s", (lead_id,))
            lead = cur.fetchone()
    if not lead:
        raise ValueError("Lead not found")

    research = dict(lead.get("research_json") or {})
    cp = dict(research.get("company_profile") or {})
    addr = str(cp.get("headquarters_address") or ((lead.get("profile_json") or {}).get("address") or {}).get("v") or "").strip()
    img_dir = Path(settings.pdf_dir) / "dossier_img" / f"lead_{lead_id}"
    sv = await fetch_lead_streetview(lead, addr, img_dir)
    research["streetview"] = sv
    if not cp.get("headquarters_address") and sv.get("formatted_address"):
        cp["headquarters_address"] = sv["formatted_address"]
        research["company_profile"] = cp

    pdf_path = lead.get("dossier_pdf_path") or ""
    if research.get("executive_summary"):
        pdf_path = generate_lead_dossier_pdf(lead, research)

    prof = dict(lead.get("profile_json") or {})
    if sv.get("formatted_address") and not (prof.get("address") or {}).get("v"):
        prof["address"] = {"v": sv["formatted_address"], "c": "f"}

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """UPDATE crm_leads
                   SET research_json=%s::jsonb, dossier_pdf_path=%s, profile_json=%s::jsonb,
                       researched_at=NOW(), updated_at=NOW()
                   WHERE id=%s""",
                (json.dumps(research, ensure_ascii=False), pdf_path, json.dumps(prof, ensure_ascii=False), lead_id),
            )
        conn.commit()
    cnt = len(sv.get("photos") or [])
    await emit_event("lead", "research", lead_id, "done" if sv.get("status") == "ok" else "fail",
                     f"Google 街景与实景核验（{lead['name']}）：{'已抓取 ' + str(cnt) + ' 张实景图' if sv.get('status') == 'ok' else sv.get('error', '未定位')}")
    return {"lead_id": lead_id, "streetview": sv, "pdf_path": pdf_path}
