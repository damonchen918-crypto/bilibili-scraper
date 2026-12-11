"""Bilibili Scraper actor: search, videos (+comments/danmaku/tags), users, popular, ranking.

Runs on Apify (apify SDK present) or locally: `python -m src --input input.json` prints JSON lines.
"""
import asyncio
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from .bili import Bili, BiliError

try:
    from apify import Actor
except ImportError:  # local run
    Actor = None


def ts(t):
    return datetime.fromtimestamp(int(t), timezone.utc).isoformat() if t else None


def strip_html(s):
    return re.sub(r"<[^>]+>", "", s or "")


def parse_bvid(s):
    m = re.search(r"(BV[0-9A-Za-z]{10})", str(s))
    if m:
        return m.group(1), None
    m = re.search(r"(?:av|aid=)(\d+)", str(s), re.I)
    return (None, int(m.group(1))) if m else (None, None)


def parse_mid(s):
    m = re.search(r"space\.bilibili\.com/(\d+)", str(s)) or re.fullmatch(r"\s*(\d+)\s*", str(s))
    return int(m.group(1)) if m else None


def norm_video(v, tags=None):
    st = v.get("stat", {})
    o = v.get("owner", {})
    return {
        "type": "video",
        "bvid": v.get("bvid"), "aid": v.get("aid"), "cid": v.get("cid"),
        "url": f"https://www.bilibili.com/video/{v.get('bvid')}",
        "title": v.get("title"), "description": v.get("desc"),
        "category": v.get("tname_v2") or v.get("tname"),
        "coverUrl": v.get("pic"), "durationSec": v.get("duration"), "parts": v.get("videos"),
        "publishedAt": ts(v.get("pubdate")),
        "isOriginal": v.get("copyright") == 1,
        "author": {"mid": o.get("mid"), "name": o.get("name"), "avatarUrl": o.get("face"),
                   "url": f"https://space.bilibili.com/{o.get('mid')}"},
        "views": st.get("view"), "likes": st.get("like"), "coins": st.get("coin"),
        "favorites": st.get("favorite"), "shares": st.get("share"),
        "comments": st.get("reply"), "danmakuCount": st.get("danmaku"),
        "tags": tags,
    }


def norm_search(r):
    return {
        "type": "searchResult",
        "bvid": r.get("bvid"), "aid": r.get("aid"),
        "url": f"https://www.bilibili.com/video/{r.get('bvid')}",
        "title": strip_html(r.get("title")), "description": r.get("description"),
        "category": r.get("typename"), "coverUrl": "https:" + r["pic"] if str(r.get("pic", "")).startswith("//") else r.get("pic"),
        "duration": r.get("duration"), "publishedAt": ts(r.get("pubdate")),
        "author": {"mid": r.get("mid"), "name": r.get("author"), "url": f"https://space.bilibili.com/{r.get('mid')}"},
        "views": r.get("play"), "likes": r.get("like"), "favorites": r.get("favorites"),
        "comments": r.get("review"), "danmakuCount": r.get("video_review"),
        "tags": [t for t in (r.get("tag") or "").split(",") if t],
    }


def norm_comment(c, bvid):
    m = c.get("member", {})
    return {
        "type": "comment", "bvid": bvid, "commentId": c.get("rpid_str"),
        "parentId": c.get("parent_str") if c.get("parent") else None,
        "text": c.get("content", {}).get("message"), "likes": c.get("like"),
        "replyCount": c.get("rcount"), "postedAt": ts(c.get("ctime")),
        "location": (c.get("reply_control") or {}).get("location", "").replace("IP属地：", "") or None,
        "user": {"mid": m.get("mid"), "name": m.get("uname"), "level": (m.get("level_info") or {}).get("current_level"),
                 "isVip": ((m.get("vip") or {}).get("vipStatus") == 1)},
    }


def norm_user(u):
    c = u.get("card", {})
    return {
        "type": "user", "mid": int(c.get("mid", 0)) or None, "url": f"https://space.bilibili.com/{c.get('mid')}",
        "name": c.get("name"), "sign": c.get("sign"), "avatarUrl": c.get("face"), "sex": c.get("sex"),
        "level": (c.get("level_info") or {}).get("current_level"),
        "followers": u.get("follower") or c.get("fans"), "following": c.get("attention"),
        "totalLikes": u.get("like_num"), "videoCount": u.get("archive_count"), "articleCount": u.get("article_count"),
        "verified": (c.get("Official") or {}).get("title") or None,
        "isVip": (c.get("vip") or {}).get("vipStatus") == 1,
    }


class Runner:
    def __init__(self, inp, emit):
        self.i = inp
        self.emit = emit
        self.b = Bili(proxy=inp.get("_proxyUrl"), delay=int(inp.get("requestDelayMs", 600)) / 1000)
        self.n = 0

    def full(self):
        return self.n >= int(self.i.get("maxItems", 1000))

    async def out(self, item):
        if not self.full():
            self.n += 1
            await self.emit(item)

    async def video_detail(self, bvid=None, aid=None):
        v = self.b.video(bvid) if bvid else self.b.get("https://api.bilibili.com/x/web-interface/view", {"aid": aid})
        tags = None
        if self.i.get("includeTags", True):
            try:
                tags = [t["tag_name"] for t in self.b.video_tags(v["bvid"]) or []]
            except BiliError:
                pass
        await self.out(norm_video(v, tags))
        if self.i.get("includeComments"):
            await self.video_comments(v)
        if self.i.get("includeDanmaku"):
            await self.video_danmaku(v)

    async def video_comments(self, v):
        lim, got, page = int(self.i.get("maxCommentsPerVideo", 100)), 0, 1
        sort = 1 if self.i.get("commentSort", "hot") == "hot" else 0
        while got < lim and not self.full():
            d = self.b.comments(v["aid"], page, sort)
            rs = d.get("replies") or []
            if not rs:
                break
            for c in rs:
                if got >= lim:
                    break
                await self.out(norm_comment(c, v["bvid"]))
                got += 1
                if self.i.get("includeReplies"):
                    for sub in c.get("replies") or []:
                        await self.out(norm_comment(sub, v["bvid"]))
            page += 1

    async def video_danmaku(self, v):
        lim = int(self.i.get("maxDanmakuPerVideo", 500))
        r = self.b.danmaku_xml(v["cid"])
        root = ET.fromstring(r.content)
        for k, d in enumerate(root.iter("d")):
            if k >= lim or self.full():
                break
            p = d.get("p", "").split(",")
            await self.out({"type": "danmaku", "bvid": v["bvid"], "text": d.text,
                            "videoTimeSec": float(p[0]) if p and p[0] else None,
                            "sentAt": ts(p[4]) if len(p) > 4 else None,
                            "mode": int(p[1]) if len(p) > 1 else None,
                            "color": f"#{int(p[3]):06x}" if len(p) > 3 and p[3].isdigit() else None})

    async def run(self):
        i = self.i
        if not any(i.get(k) for k in ("searchKeywords", "videoUrls", "userUrls", "popular", "ranking")):
            # Empty input (e.g. Apify Store health check): return a small sample instead of nothing.
            i["popular"], i["maxPopular"] = True, min(int(i.get("maxPopular", 20)), 20)
        for kw in i.get("searchKeywords") or []:
            got, page = 0, 1
            lim = int(i.get("maxResultsPerKeyword", 50))
            order = i.get("searchSort", "totalrank")
            while got < lim and not self.full() and page <= 50:
                d = self.b.search_videos(kw, page, order)
                rs = d.get("result") or []
                if not rs:
                    break
                for r in rs:
                    if got >= lim:
                        break
                    got += 1
                    if i.get("searchFetchDetails"):
                        await self.video_detail(bvid=r["bvid"])
                    else:
                        item = norm_search(r)
                        item["keyword"] = kw
                        await self.out(item)
                page += 1
        for u in i.get("videoUrls") or []:
            bv, aid = parse_bvid(u)
            if not (bv or aid):
                await self.out({"type": "error", "input": u, "error": "not a Bilibili video URL/BV id"})
                continue
            try:
                await self.video_detail(bv, aid)
            except BiliError as e:
                await self.out({"type": "error", "input": u, "error": str(e)})
        for u in i.get("userUrls") or []:
            mid = parse_mid(u)
            if not mid:
                await self.out({"type": "error", "input": u, "error": "not a Bilibili space URL/mid"})
                continue
            try:
                await self.out(norm_user(self.b.user_card(mid)))
                lim, got, page = int(i.get("maxVideosPerUser", 0)), 0, 1
                while got < lim and not self.full():
                    vl = (self.b.user_videos(mid, page).get("list") or {}).get("vlist") or []
                    if not vl:
                        break
                    for v in vl:
                        if got >= lim:
                            break
                        got += 1
                        await self.out({"type": "userVideo", "mid": mid, "bvid": v.get("bvid"),
                                        "url": f"https://www.bilibili.com/video/{v.get('bvid')}",
                                        "title": v.get("title"), "description": v.get("description"),
                                        "views": v.get("play"), "comments": v.get("comment"),
                                        "length": v.get("length"), "publishedAt": ts(v.get("created"))})
                    page += 1
            except BiliError as e:
                await self.out({"type": "error", "input": u, "error": str(e)})
        if i.get("popular"):
            got, page = 0, 1
            lim = int(i.get("maxPopular", 100))
            while got < lim and not self.full():
                d = self.b.popular(page)
                for v in d.get("list") or []:
                    if got >= lim:
                        break
                    got += 1
                    item = norm_video(v)
                    item["type"] = "popular"
                    await self.out(item)
                if d.get("no_more") or not d.get("list"):
                    break
                page += 1
        if i.get("ranking"):
            for k, v in enumerate(self.b.ranking(int(i.get("rankingCategoryId", 0))).get("list") or []):
                item = norm_video(v)
                item.update(type="ranking", rank=k + 1, score=v.get("score"))
                await self.out(item)


async def main():
    if Actor is None:
        path = sys.argv[sys.argv.index("--input") + 1] if "--input" in sys.argv else None
        inp = json.load(open(path)) if path else {"searchKeywords": ["python"], "maxItems": 5}

        async def emit(x):
            print(json.dumps(x, ensure_ascii=False))
        r = Runner(inp, emit)
        await r.run()
        print(f"# items: {r.n}", file=sys.stderr)
        return

    async with Actor:
        inp = await Actor.get_input() or {}
        pc = inp.get("proxyConfiguration")
        if pc:
            cfg = await Actor.create_proxy_configuration(actor_proxy_input=pc)
            if cfg:
                inp["_proxyUrl"] = await cfg.new_url()

        errors = []

        async def emit(x):
            # Errors are not dataset items, so they are never charged (pricing = per dataset item).
            if x.get("type") == "error":
                errors.append(x)
                r.n -= 1
                Actor.log.warning(f"Skipped {x.get('input')}: {x.get('error')}")
                return
            res = await Actor.push_data(x)
            if getattr(res, "event_charge_limit_reached", False):
                Actor.log.info("Max total charge reached - stopping.")
                r.n = 10**9  # makes Runner.full() true
        r = Runner(inp, emit)
        await r.run()
        if errors:
            await Actor.set_value("ERRORS", errors)
        Actor.log.info(f"Done. Errors: {len(errors)}")


if __name__ == "__main__":
    asyncio.run(main())
