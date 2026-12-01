# Bilibili Scraper (B站) — videos, danmaku, creators, trending

Extract public data from **Bilibili (哔哩哔哩)**, China's largest video community for Gen-Z, anime, gaming, tech and education — **no login, no cookies**, clean English field names, pay only for results.

## What you can get

| Input | Output (`type`) |
|---|---|
| Search keywords (Chinese or English) | `searchResult` – title, author, views, likes, favorites, comments, danmaku count, tags, publish date |
| Video URLs / BV ids | `video` – full stats (views, likes, **coins**, favorites, shares, comments, danmaku), category, duration, tags, author |
| + `includeDanmaku` | `danmaku` – bullet comments with video timestamp, send time, mode and color (up to 3,000 per video) |
| + `includeComments` | `comment` – top hot comments with likes, reply count, user level, IP location |
| Creator (UP主) space URLs / mids | `user` – followers, following, total likes, video count, verification; `userVideo` – their latest uploads |
| `popular` / `ranking` | `popular`, `ranking` – the Popular board (综合热门) and Top-100 ranking (排行榜) with full stats |

Typical uses: Chinese market & trend research, brand / KOL (UP主) discovery, competitor monitoring, audience sentiment from danmaku, datasets for NLP.

## Example input

```json
{
  "searchKeywords": ["机器学习", "iPhone 17"],
  "maxResultsPerKeyword": 100,
  "videoUrls": ["https://www.bilibili.com/video/BV1rpWjevEip"],
  "includeDanmaku": true,
  "userUrls": ["https://space.bilibili.com/946974"],
  "ranking": true,
  "maxItems": 1000
}
```

## Example output

```json
{
 "type": "video",
 "bvid": "BV1rpWjevEip",
 "title": "【全748集】目前B站最全最细的Python零基础全套教程，2026最新版，包含…",
 "views": 22180189,
 "likes": 612862,
 "coins": 431787,
 "favorites": 937041,
 "shares": 108724,
 "comments": 376150,
 "danmakuCount": 138206,
 "tags": [
  "IT",
  "编程语言",
  "计算机"
 ],
 "author": {
  "mid": 3546597933714079,
  "name": "Python官方课程",
  "url": "https://space.bilibili.com/3546597933714079"
 },
 "publishedAt": "2024-08-22T14:59:18+00:00"
}
```

## Pricing

Pay per result: **$4 per 1,000 results** (every dataset item). Invalid inputs are skipped, logged and saved to the `ERRORS` key - never charged. Set `maxItems` to cap the cost of a run. Failed lookups are free.

## Honest limitations

- **Comments:** Bilibili shows only the top ~3 comments to logged-out visitors, so `includeComments` returns at most ~3 hot comments per video. We don't ask for your account cookies.
- **Subtitles** require login and are not included.
- Search returns at most 1,000 results per keyword (Bilibili's own limit: 50 pages × 20).
- If you hit rate limits, increase `requestDelayMs` or use residential proxy.

## Notes

Only publicly visible data is collected. You are responsible for using the data in line with applicable laws and Bilibili's terms.
