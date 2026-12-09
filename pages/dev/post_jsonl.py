"""Posts a JSONL file of page documents to a local Solr the way the indexing scripts do: through the "script" update chain
(update-script.js merges documents that are already in the index) with overwrite=false.

    docker run --rm --network pages-dev -v "$PWD":/w -v /path/to/dir:/data -w /w python:3.12-slim \
        python post_jsonl.py /data/roteiro.jsonl [http://solr:8983/solr/pages] [batch size]

Each batch is committed before the next one, because the script only sees committed documents (it looks the previous
version up in the searcher), so a document and a later one with the same id in the same file are merged only if they are
in different batches. The indexer writes each id once per crawl, so this does not matter for a single collection.
"""
import json
import sys
import time
import urllib.parse
import urllib.request


def post(solr, docs):
    params = urllib.parse.urlencode({"update.chain": "script", "overwrite": "false", "commit": "true"})
    request = urllib.request.Request(solr + "/update?" + params, data=json.dumps(docs).encode("utf-8"),
                                     headers={"Content-Type": "application/json; charset=utf-8"})
    with urllib.request.urlopen(request, timeout=600) as response:
        return json.load(response)["responseHeader"]["status"]


def main():
    path = sys.argv[1]
    solr = sys.argv[2] if len(sys.argv) > 2 else "http://solr:8983/solr/pages"
    size = int(sys.argv[3]) if len(sys.argv) > 3 else 500
    batch, posted, started = [], 0, time.time()
    with open(path, encoding="utf-8") as lines:
        for line in lines:
            if not line.strip():
                continue
            batch.append(json.loads(line))
            if len(batch) == size:
                post(solr, batch)
                posted += len(batch)
                batch = []
                print("posted %d documents (%.0fs)" % (posted, time.time() - started), flush=True)
    if batch:
        post(solr, batch)
        posted += len(batch)
    print("posted %d documents in %.0fs" % (posted, time.time() - started))


main()
