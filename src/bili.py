"""Bilibili public-API client (no login). WBI signing + buvid cookies."""
import hashlib
import re
import time
import urllib.parse

import httpx

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
MIXIN = [46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35, 27, 43, 5, 49,
         33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13, 37, 48, 7, 16, 24, 55, 40,
         61, 26, 17, 0, 1, 60, 51, 30, 4, 22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11,
         36, 20, 34, 44, 52]
# browser-fingerprint params required by space endpoints (else -352)
DM = {"dm_img_list": "[]",
      "dm_img_str": "V2ViR0wgMS4wIChPcGVuR0wgRVMgMi4wIENocm9taXVtKQ",
      "dm_cover_img_str": "QU5HTEUgKEludGVsLCBJbnRlbChSKSBIRCBHcmFwaGljcyA2MzAgKDB4MDAwMDU5MUIpIERpcmVjdDNEMTEgdnNfNV8wIHBzXzVfMCwgRDNEMTEpR29vZ2xlIEluYy4gKEludGVsKQ",
      "dm_img_inter": '{"ds":[],"wh":[0,0,0],"of":[0,0,0]}'}


class BiliError(Exception):
    def __init__(self, code, msg):
        super().__init__(f"{code}: {msg}")
        self.code = code


class Bili:
    def __init__(self, proxy=None, delay=0.6):
        self.c = httpx.Client(headers={"User-Agent": UA, "Referer": "https://www.bilibili.com/",
                                       "Origin": "https://www.bilibili.com"},
                              proxy=proxy, timeout=20, follow_redirects=True)
        self.delay = delay
        self._mixin = None
        self._last = 0.0
        self._init_cookies()

    def _init_cookies(self):
        try:
            r = self.c.get("https://api.bilibili.com/x/frontend/finger/spi").json()["data"]
            self.c.cookies.set("buvid3", r["b_3"], domain=".bilibili.com")
            self.c.cookies.set("buvid4", r["b_4"], domain=".bilibili.com")
        except Exception:
            self.c.get("https://www.bilibili.com/")

    def _mixin_key(self):
        if not self._mixin:
            d = self.c.get("https://api.bilibili.com/x/web-interface/nav").json()["data"]["wbi_img"]
            k = d["img_url"].rsplit("/", 1)[1].split(".")[0] + d["sub_url"].rsplit("/", 1)[1].split(".")[0]
            self._mixin = "".join(k[i] for i in MIXIN)[:32]
        return self._mixin

    def _sign(self, params):
        p = dict(params, wts=int(time.time()))
        p = {k: re.sub(r"[!'()*]", "", str(v)) for k, v in sorted(p.items())}
        q = urllib.parse.urlencode(p)
        p["w_rid"] = hashlib.md5((q + self._mixin_key()).encode()).hexdigest()
        return p

    def get(self, url, params=None, wbi=False, retries=4, raw=False):
        params = params or {}
        for i in range(retries):
            wait = self.delay - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            try:
                r = self.c.get(url, params=self._sign(params) if wbi else params)
            except httpx.HTTPError:
                time.sleep(2 * (i + 1))
                continue
            if raw:
                if r.status_code == 200:
                    return r
                time.sleep(2 * (i + 1))
                continue
            try:
                j = r.json()
            except ValueError:
                time.sleep(2 * (i + 1))
                continue
            if j.get("code") == 0:
                return j.get("data") if "data" in j else j.get("result")
            if j.get("code") in (-412, -352, -509, -799):  # rate limited / risk control
                self._mixin = None
                time.sleep(3 * (i + 1))
                continue
            raise BiliError(j.get("code"), j.get("message"))
        raise BiliError(-1, f"gave up after {retries} tries: {url}")

    # --- endpoints ---
    def search_videos(self, keyword, page=1, order="totalrank"):
        return self.get("https://api.bilibili.com/x/web-interface/wbi/search/type",
                        {"search_type": "video", "keyword": keyword, "page": page, "order": order}, wbi=True)

    def video(self, bvid):
        return self.get("https://api.bilibili.com/x/web-interface/view", {"bvid": bvid})

    def video_tags(self, bvid):
        return self.get("https://api.bilibili.com/x/tag/archive/tags", {"bvid": bvid})

    def comments(self, aid, page=1, sort=1):
        return self.get("https://api.bilibili.com/x/v2/reply", {"type": 1, "oid": aid, "pn": page, "ps": 20, "sort": sort})

    def replies(self, aid, root, page=1):
        return self.get("https://api.bilibili.com/x/v2/reply/reply", {"type": 1, "oid": aid, "root": root, "pn": page, "ps": 20})

    def danmaku_xml(self, cid):
        return self.get("https://comment.bilibili.com/%d.xml" % cid, raw=True)

    def user_card(self, mid):
        return self.get("https://api.bilibili.com/x/web-interface/card", {"mid": mid, "photo": "false"})

    def user_videos(self, mid, page=1):
        return self.get("https://api.bilibili.com/x/space/wbi/arc/search",
                        dict({"mid": mid, "pn": page, "ps": 30, "order": "pubdate"}, **DM), wbi=True)

    def popular(self, page=1):
        return self.get("https://api.bilibili.com/x/web-interface/popular", {"pn": page, "ps": 20})

    def ranking(self, rid=0):
        return self.get("https://api.bilibili.com/x/web-interface/ranking/v2", {"rid": rid, "type": "all"})

    def player(self, aid, cid):
        return self.get("https://api.bilibili.com/x/player/wbi/v2", {"aid": aid, "cid": cid}, wbi=True)
