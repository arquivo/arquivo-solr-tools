"""Builds a synthetic second crawl from the documents of an indexer output, to exercise the merge and the capture
queries with real content: every document of a sample gets one more capture, in another collection, ten years later,
on a subdomain of its host ("(com,geocities,blog,)/..."). Posting it after the first crawl merges it into the same
documents (same id).

    python make_second_crawl.py /data/roteiro.jsonl /data/roteiroB.jsonl RoteiroB [every Nth document]
"""
import json
import sys

import capture_fields as cf

source, target, collection = sys.argv[1], sys.argv[2], sys.argv[3]
every = int(sys.argv[4]) if len(sys.argv) > 4 else 1
written = 0
with open(source, encoding="utf-8") as lines, open(target, "w", encoding="utf-8") as out:
    for number, line in enumerate(lines):
        if number % every:
            continue
        doc = json.loads(line)
        surt, timestamp = doc["surtOldest"], doc["surtTimestampCollection"][0].split(" ")[1]
        host = cf.host_surt(surt)
        if host is None:
            continue
        new_surt = host[:-2] + ",blog,)" + surt[len(surt.split(")")[0]) + 1:] if ")" in surt else surt + "blog,)"
        new_timestamp = str(int(timestamp[:4]) + 10) + timestamp[4:]
        fields = cf.capture_fields(new_surt, new_timestamp, collection)
        doc.update({
            "collections": [collection], "collectionOldest": collection,
            "dateOldest": fields["capturedTimestamps"], "dateLatest": fields["capturedTimestamps"], "timeRange": 0,
            "surts": [new_surt], "surtOldest": new_surt, "captureCount": 1,
            "surtTimestampCollection": [fields["surtTimestampCollection"]],
            "capturedTimestamps": [fields["capturedTimestamps"]],
            "attributeHashDay": fields["attributeHashDay"],
            "surtDomains": fields["surtDomains"],
        })
        out.write(json.dumps(doc, ensure_ascii=False) + "\n")
        written += 1
print("wrote", written, "documents")
