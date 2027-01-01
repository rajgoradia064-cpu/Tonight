"""Fetches posters and details from TMDB for every title in index.html."""
import json, os, re, sys, time, urllib.parse, urllib.request

KEY = os.environ.get("TMDB_KEY", "")
API = "https://api.themoviedb.org/3"
LANG = {"Hindi": "hi", "English": "en", "Gujrati": "gu"}
APPS = {"netflix": "Netflix", "amazon prime": "Prime", "hotstar": "Hotstar", "sony": "SonyLIV", "zee5": "ZEE5"}


def get(path, **q):
    q["api_key"] = KEY
    url = f"{API}{path}?{urllib.parse.urlencode(q)}"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return json.load(r)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2)


def fetch(name, lang, length):
    kind = "movie" if length == "f" else "tv"
    clean = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    results = get(f"/search/{kind}", query=name)["results"]
    results = [r for r in results if r.get("original_language") == LANG[lang]]
    if not results:
        return None
    exact = [r for r in results if clean(r.get("title") or r.get("name", "")) == clean(name)]
    best = max(exact or results, key=lambda r: r.get("vote_count", 0))
    info, d = details(kind, best["id"])
    print(f"{name} -> {d.get('title') or d.get('name')} ({(d.get('release_date') or d.get('first_air_date') or '?')[:4]})")
    return info


def details(kind, tmdb_id):
    d = get(f"/{kind}/{tmdb_id}", append_to_response="credits,watch/providers")
    if kind == "movie":
        makers = [c["name"] for c in d["credits"]["crew"] if c["job"] == "Director"]
    else:
        makers = [c["name"] for c in d.get("created_by", [])]
    india = d["watch/providers"]["results"].get("IN", {})
    providers = [p["provider_name"] for p in india.get("flatrate", [])]
    apps = sorted({v for p in providers for k, v in APPS.items() if k in p.lower()})
    info = {
        "genres": ", ".join(g["name"] for g in d.get("genres", [])[:2]),
        "overview": d.get("overview", ""),
        "director": ", ".join(makers[:2]),
        "cast": ", ".join(c["name"] for c in d["credits"]["cast"][:3]),
        "apps": apps,
        "elsewhere": bool(providers) and not apps,
    }
    if d.get("poster_path"):
        os.makedirs("posters", exist_ok=True)
        file = f"posters/{kind}-{tmdb_id}.jpg"
        urllib.request.urlretrieve("https://image.tmdb.org/t/p/w342" + d["poster_path"], file)
        info["poster"] = file
    info["id"] = f"{kind}-{tmdb_id}"
    return info, d


# ---- automatic titles -------------------------------------------------------
# language code: (name used by the app, min votes film, min votes show, min rating, films, shows)
GROUPS = {"hi": ("Hindi", 60, 10, 6.5, 100, 50), "en": ("English", 1500, 500, 7.0, 100, 50),
          "gu": ("Gujrati", 3, 2, 6.0, 40, 10)}
SEEN = ["Bhool Bhulaiyaa", "Bawaal", "Chal Man Jeetva Jaiye", "The Big Bang Theory", "The Office"]
SKIP = "99,10762,10763,10764,10766,10767"  # documentary, kids, news, reality, soap, talk
MOODS = {"l": {35}, "t": {18, 36, 10752, 10768, 878, 10765}, "x": {53, 80, 9648, 27, 28, 12, 10759},
         "c": {10749, 10751, 10402, 16}}


def clean(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def provider_ids(kind):
    found = get(f"/watch/providers/{kind}", watch_region="IN")["results"]
    return "|".join(str(p["provider_id"]) for p in found if any(k in p["provider_name"].lower() for k in APPS))


def discover(data, curated):
    names = {clean(n) for n in curated} | {clean(n) for n in SEEN}
    ids = {i["id"] for i in data.values()}
    for kind in ("movie", "tv"):
        providers = provider_ids(kind)
        if not providers:
            print("No provider ids for", kind)
            continue
        for code, (lang, votes_film, votes_show, rating, films, shows) in GROUPS.items():
            want = films if kind == "movie" else shows
            added = 0
            for page in range(1, 11):
                res = get(f"/discover/{kind}", with_original_language=code, watch_region="IN",
                          with_watch_providers=providers, with_watch_monetization_types="flatrate",
                          without_genres=SKIP, include_adult="false", sort_by="popularity.desc",
                          page=page, **{"vote_count.gte": votes_film if kind == "movie" else votes_show,
                                        "vote_average.gte": rating})
                for r in res["results"]:
                    title = r.get("title") or r.get("name")
                    if added >= want or clean(title) in names or f"{kind}-{r['id']}" in ids:
                        continue
                    try:
                        info, d = details(kind, r["id"])
                    except Exception as e:
                        print("FAILED:", title, type(e).__name__)
                        continue
                    if not info["apps"]:
                        continue
                    genres = {g["id"] for g in d.get("genres", [])}
                    if kind == "movie":
                        length = "f"
                    else:
                        runtimes = d.get("episode_run_time") or [(d.get("last_episode_to_air") or {}).get("runtime")]
                        minutes = runtimes[0] or (25 if 35 in genres else 50)
                        length = "s" if minutes < 40 else "h"
                    mood = "".join(m for m, g in MOODS.items() if genres & g) or "t"
                    fam = bool(genres & {10751}) and not genres & {27, 53, 80}
                    key = title if title not in data else f"{title} ({(d.get('release_date') or d.get('first_air_date') or '?')[:4]})"
                    data[key] = dict(info, auto=1, lang=lang, len=length, m=mood, fam=fam)
                    ids.add(info["id"])
                    names.add(clean(title))
                    added += 1
                if added >= want or page >= res.get("total_pages", 1):
                    break
            print(f"Automatic {lang} {kind}: {added} added")


def main():
    if not KEY:
        sys.exit("TMDB_KEY is missing. Add it under Settings > Secrets and variables > Actions.")
    rows = open("index.html", encoding="utf-8").read().split("const T=`")[1].split("`")[0].split("\n")
    data = {}
    for row in rows:
        name, lang, length = row.split("|")[:3]
        try:
            info = fetch(name, lang, length)
            if info:
                data[name] = info
            else:
                print("NOT FOUND:", name)
        except Exception as e:
            print("FAILED:", name, type(e).__name__)
    if not data:
        sys.exit("Nothing fetched. Check the key.")
    curated = [row.split("|")[0] for row in rows]
    mine = len(data)
    try:
        discover(data, curated)
    except Exception as e:
        print("Automatic list FAILED:", type(e).__name__)
    print(len(data) - mine, "automatic titles added")
    json.dump(data, open("data.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(mine, "of", len(rows), "hand-picked titles saved,", len(data), "in total")


if __name__ == "__main__":
    main()
