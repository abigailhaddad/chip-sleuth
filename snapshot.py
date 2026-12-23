"""Keep a copy of everything that still shows the chip names, before it gets edited.

Usage: python3 snapshot.py

Alternate names are searched across all of GitHub; real names only in the watched repos.
Writes data/snapshot/<date>/{threads,commits,code}.jsonl.gz. Safe to rerun: it skips what it has.
"""
import chipnames
import base64
import datetime as dt
import gzip
import json
import urllib.parse

from common import DATA, gh
from history import graphql  # waits out rate limits
from tracker import REPOS

ALTERNATE = chipnames.WATCH + ["CF-NG-GBZZ3"]
REAL = ["B300", "GB300", "B200", "GB200"]
OUT = DATA / "snapshot" / str(dt.date.today())

POST = "url createdAt lastEditedAt body author{login} userContentEdits(first:50){nodes{editedAt editor{login} diff}}"


def save(kind, row):
    with gzip.open(OUT / f"{kind}.jsonl.gz", "at") as f:
        f.write(json.dumps(row) + "\n")


def have(kind):
    path = OUT / f"{kind}.jsonl.gz"
    if not path.exists():
        return set()
    with gzip.open(path, "rt") as f:
        return {json.loads(line)["key"] for line in f}


def search(endpoint, query, gaps):
    path = f"search/{endpoint}?per_page=100&q={urllib.parse.quote(query)}"
    while path:
        page, path, err = gh(path)
        if err:
            gaps.append(f"{endpoint} {query}: error {err}")
            return
        if page["total_count"] > 1000:
            note = f"{endpoint} {query}: {page['total_count']} results, only 1000 returned"
            if note not in gaps:
                gaps.append(note)
        yield from page["items"]


def pages(node_id, type_name, connection, inner):
    query = f"""query($id:ID!,$after:String){{node(id:$id){{... on {type_name}{{
      {connection}(first:50,after:$after){{pageInfo{{hasNextPage endCursor}} nodes{{{inner}}}}}}}}}}}"""
    after = None
    while True:
        fields = [("id", node_id)] + ([("after", after)] if after else [])
        page = graphql(query, fields)["node"][connection]
        yield from page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            return
        after = page["pageInfo"]["endCursor"]


def thread(node_id, is_pull):
    kind = "PullRequest" if is_pull else "Issue"
    head = graphql(f"query($id:ID!){{node(id:$id){{... on {kind}{{title {POST}}}}}}}", [("id", node_id)])["node"]
    posts = [head] + list(pages(node_id, kind, "comments", POST))
    if is_pull:
        for review in pages(node_id, kind, "reviews", "id " + POST):
            posts.append(review)
            posts += pages(review["id"], "PullRequestReview", "comments", POST)
    return {"title": head["title"], "posts": posts}


def queries():
    for name in ALTERNATE:
        yield name, f'"{name}"'
    for repo in REPOS:
        for name in REAL:
            yield name, f"{name} repo:{repo}"


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    gaps = []

    done = have("commits")
    for name, q in queries():
        for c in search("commits", q, gaps):
            if c["html_url"] not in done:
                done.add(c["html_url"])
                save("commits", {"key": c["html_url"], "term": name, "message": c["commit"]["message"],
                                 "date": c["commit"]["author"]["date"],
                                 "login": (c.get("author") or {}).get("login")})
    print("commits", len(done), flush=True)

    done = have("code")
    for name in ALTERNATE:
        for item in search("code", f'"{name}"', gaps):
            if item["html_url"] in done:
                continue
            body, _, err = gh(item["url"].split("api.github.com/")[1])
            if err or not isinstance(body, dict) or body.get("encoding") != "base64":
                gaps.append(f"code {item['html_url']}: not saved ({err or 'too large or not a file'})")
                continue
            text = base64.b64decode(body["content"]).decode("utf-8", "replace")
            done.add(item["html_url"])
            save("code", {"key": item["html_url"], "term": name, "text": text})
    print("code files", len(done), flush=True)

    done = have("threads")
    wanted = {}
    # Alternate names first: they are the rarest and the most likely to be cleaned up.
    for name, q in queries():
        for kind in ("is:issue", "is:pull-request"):
            for t in search("issues", f"{q} {kind}", gaps):
                wanted.setdefault(t["html_url"], (t["node_id"], "pull_request" in t, name))
    print("threads to save", len(wanted), flush=True)
    for i, (url, (node_id, is_pull, name)) in enumerate(wanted.items()):
        if url in done:
            continue
        try:
            save("threads", dict(thread(node_id, is_pull), key=url, term=name))
        except RuntimeError as err:
            gaps.append(f"{url}: not saved ({err})")
        if not i % 200:
            print("saved", i, flush=True)

    (OUT / "gaps.txt").write_text("\n".join(gaps) + "\n")
    print("done;", len(gaps), "gaps, see gaps.txt")


if __name__ == "__main__":
    main()
