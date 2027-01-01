"""Fetches posters and details from TMDB for every title in index.html."""
import json, os, re, sys, urllib.parse, urllib.request

KEY = os.environ.get("TMDB_KEY", "")
API = "https://api.themoviedb.org/3"
LANG = {"Hindi": "hi", "English": "en", "Gujrati": "gu"}
APPS = {"netflix": "Netflix", "amazon prime": "Prime", "hotstar": "Hotstar", "sony": "SonyLIV", "zee5": "ZEE5"}


def get(path, **q):
    q["api_key"] = KEY
    with urllib.request.urlopen(f"{API}{path}?{urllib.parse.urlencode(q)}", timeout=30) as r:
        return json.load(r)


def fetch(name, lang, length):
    kind = "movie" if length == "f" else "tv"
    clean = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    results = get(f"/search/{kind}", query=name)["results"]
    results = [r for r in results if r.get("original_language") == LANG[lang]]
    if not results:
        return None
    exact = [r for r in results if clean(r.get("title") or r.get("name", "")) == clean(name)]
    best = max(exact or results, key=lambda r: r.get("vote_count", 0))
    d = get(f"/{kind}/{best['id']}", append_to_response="credits,watch/providers")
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
        file = f"posters/{kind}-{best['id']}.jpg"
        urllib.request.urlretrieve("https://image.tmdb.org/t/p/w500" + d["poster_path"], file)
        info["poster"] = file
    print(f"{name} -> {d.get('title') or d.get('name')} ({(d.get('release_date') or d.get('first_air_date') or '?')[:4]})")
    return info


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
    json.dump(data, open("data.json", "w", encoding="utf-8"), ensure_ascii=False)
    print(len(data), "of", len(rows), "titles saved")


if __name__ == "__main__":
    main()
