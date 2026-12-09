"""Tests of update-script.js against a running local Solr (see docker-compose.yml). Run inside Docker, on the same network:

    docker run --rm --network pages-dev -v "$PWD":/w -w /w -e SOLR=http://solr:8983/solr/pages python:3.12-slim \
        python test_update_script.py
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import capture_fields as cf

SOLR = os.environ.get("SOLR", "http://solr:8983/solr/pages")
failures = 0


def request(path, body=None, params=None):
    url = SOLR + path + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(error.read().decode()) from error


def post(doc):
    """Posts like the indexing scripts do: through the script chain, without overwrite."""
    request("/update", [doc], {"update.chain": "script", "overwrite": "false", "commit": "true"})


def get(doc_id):
    docs = request("/select", params={"q": "id:" + doc_id, "fl": "*", "rows": 1})["response"]["docs"]
    return docs[0] if docs else None


def make_doc(doc_id, captures, **overrides):
    """A document as the indexer emits it, for the given (surt, timestamp, collection) captures."""
    fields = [cf.capture_fields(*capture) for capture in captures]
    moments = sorted(f["capturedTimestamps"] for f in fields)
    oldest = min(captures, key=lambda c: c[1])
    doc = {
        "id": doc_id,
        "collections": sorted({c[2] for c in captures}),
        "collectionOldest": oldest[2],
        "content": ["content of " + doc_id],
        "type": "text/html",
        "dateOldest": moments[0],
        "dateLatest": moments[-1],
        "timeRange": 0,
        "surts": sorted({c[0] for c in captures}),
        "urlTokens": ["tokens of " + doc_id],
        "title": ["title of " + doc_id],
        "surtOldest": oldest[0],
        "inlinksInternal": 1,
        "inlinksExternal": 0,
        "inlinkAnchorsInternal": "anchor",
        "inlinkAnchorsExternal": "",
        "captureCount": len(captures),
        "language": "pt",
        "languageConfidence": "HIGH",
        "fileExtension": "html",
        "surtTimestampCollection": [f["surtTimestampCollection"] for f in fields],
        "capturedTimestamps": [f["capturedTimestamps"] for f in fields],
        "attributeHashDay": [v for f in fields for v in f["attributeHashDay"]],
        "surtDomains": sorted({t for f in fields for t in f["surtDomains"]}),
    }
    doc.update(overrides)
    return doc


def check(name, condition, detail=""):
    global failures
    if not condition:
        failures += 1
    print(("PASS " if condition else "FAIL ") + name + ("" if condition else "  -> " + str(detail)))


def as_set(values):
    return set(values or [])


def iso(timestamp):
    return cf.iso_timestamp(timestamp)


def solr_iso(value):
    """Dates come back from Solr as ISO strings, possibly with milliseconds."""
    return datetime.strptime(value.replace(".000Z", "Z"), "%Y-%m-%dT%H:%M:%SZ").strftime("%Y%m%d%H%M%S")


def main():
    request("/update", {"delete": {"query": "*:*"}}, {"commit": "true"})

    # 1. a brand new document keeps what the indexer sent, and gets surtDomainOldest
    a1 = ("(pt,fccn,filesender,)/something", "20150402101530", "AWP12")
    post(make_doc("doc-a", [a1]))
    doc = get("doc-a")
    check("new doc: stored", doc is not None)
    check("new doc: surtTimestampCollection", doc["surtTimestampCollection"] == ["(pt,fccn,filesender,)/something 20150402101530 AWP12"], doc.get("surtTimestampCollection"))
    check("new doc: capturedTimestamps", [solr_iso(v) for v in doc["capturedTimestamps"]] == ["20150402101530"], doc.get("capturedTimestamps"))
    check("new doc: attributeHashDay", as_set(map(str, doc["attributeHashDay"])) == as_set(cf.attribute_values(*a1)), doc.get("attributeHashDay"))
    check("new doc: surtDomains", as_set(doc["surtDomains"]) == as_set(cf.surt_domains(a1[0])), doc.get("surtDomains"))
    check("new doc: surtDomainOldest", doc["surtDomainOldest"] == "(pt,fccn,filesender,)", doc.get("surtDomainOldest"))
    check("new doc: signed longs round-trip (some values are negative)", any(int(v) < 0 for v in doc["attributeHashDay"]), doc.get("attributeHashDay"))

    # 2. a second crawl of the same content (other collection, other url, older) is merged into the same document
    a2 = ("(pt,sapo,blogs,x,)/post", "20100101120000", "EAWP10-2")
    post(make_doc("doc-a", [a2], captureCount=1))
    check("merge: one document", request("/select", params={"q": "id:doc-a", "rows": 0})["response"]["numFound"] == 1)
    doc = get("doc-a")
    expected_stc = {cf.capture_fields(*c)["surtTimestampCollection"] for c in (a1, a2)}
    check("merge: surtTimestampCollection has both", as_set(doc["surtTimestampCollection"]) == expected_stc, doc.get("surtTimestampCollection"))
    check("merge: old values first", doc["surtTimestampCollection"][0].endswith("AWP12"), doc.get("surtTimestampCollection"))
    check("merge: capturedTimestamps has both", sorted(solr_iso(v) for v in doc["capturedTimestamps"]) == ["20100101120000", "20150402101530"], doc.get("capturedTimestamps"))
    expected_hash = as_set(cf.attribute_values(*a1)) | as_set(cf.attribute_values(*a2))
    check("merge: attributeHashDay has the values of both, as exact strings", as_set(map(str, doc["attributeHashDay"])) == expected_hash,
          sorted(as_set(map(str, doc["attributeHashDay"])) ^ expected_hash))
    check("merge: surtDomains has both", as_set(doc["surtDomains"]) == as_set(cf.surt_domains(a1[0])) | as_set(cf.surt_domains(a2[0])), doc.get("surtDomains"))
    check("merge: collections", as_set(doc["collections"]) == {"AWP12", "EAWP10-2"}, doc.get("collections"))
    check("merge: captureCount summed", doc["captureCount"] == 2, doc.get("captureCount"))
    check("merge: oldest wins (surtOldest, collectionOldest, dateOldest)",
          doc["surtOldest"] == a2[0] and doc["collectionOldest"] == "EAWP10-2" and solr_iso(doc["dateOldest"]) == "20100101120000",
          (doc.get("surtOldest"), doc.get("collectionOldest"), doc.get("dateOldest")))
    check("merge: surtDomainOldest follows surtOldest", doc["surtDomainOldest"] == "(pt,sapo,blogs,x,)", doc.get("surtDomainOldest"))
    check("merge: dateLatest", solr_iso(doc["dateLatest"]) == "20150402101530", doc.get("dateLatest"))

    # 3. posting the same capture again does not duplicate any capture value
    post(make_doc("doc-a", [a1], captureCount=0))
    doc = get("doc-a")
    check("repost: no duplicate captures", len(doc["surtTimestampCollection"]) == 2 and len(doc["capturedTimestamps"]) == 2, (doc.get("surtTimestampCollection"), doc.get("capturedTimestamps")))
    check("repost: attributeHashDay not duplicated", len(doc["attributeHashDay"]) == len(expected_hash), len(doc["attributeHashDay"]))

    # 4. the cap: below it everything incoming is added, at or above it nothing is
    many = [("(pt,big,)/p%d" % i, "2001%02d%02d000000" % (1 + i % 12, 1 + i % 28), "AWP1") for i in range(99)]
    post(make_doc("doc-cap", many))
    doc = get("doc-cap")
    check("cap: first crawl stored with 99 captures", len(doc["surtTimestampCollection"]) == 99, len(doc.get("surtTimestampCollection", [])))
    extra = [("(pt,more,)/%d" % i, "2005010100000%d" % i, "AWP2") for i in range(3)]
    post(make_doc("doc-cap", extra))
    doc = get("doc-cap")
    check("cap: below the cap all incoming captures are added (99 -> 102)", len(doc["surtTimestampCollection"]) == 102, len(doc["surtTimestampCollection"]))
    expected_attrs = {v for c in many + extra for v in cf.attribute_values(*c)}
    check("cap: attributeHashDay consistent with the captures", as_set(map(str, doc["attributeHashDay"])) == expected_attrs, len(doc["attributeHashDay"]))
    rejected = [("(pt,rejected,)/x", "20060101000000", "AWP3")]
    post(make_doc("doc-cap", rejected, captureCount=1))
    doc = get("doc-cap")
    check("cap: at or above the cap no incoming capture value is added to any field",
          len(doc["surtTimestampCollection"]) == 102 and len(doc["capturedTimestamps"]) == len(set(map(solr_iso, doc["capturedTimestamps"])))
          and not any("rejected" in v for v in doc["surtTimestampCollection"] + doc["surtDomains"] + doc["surts"])
          and "AWP3" not in doc["collections"] and as_set(map(str, doc["attributeHashDay"])) == expected_attrs,
          (len(doc["surtTimestampCollection"]), doc.get("collections")))
    check("cap: counts still update", doc["captureCount"] == 99 + 3 + 1, doc.get("captureCount"))

    # 5. queries the new fields are meant to serve
    hash_a = lambda key, day: str(cf.attribute_value(key, day))
    day = cf.day_number("20150402101530")

    def count(q=None, fq=None):
        params = {"q": q or "*:*", "rows": 0}
        if fq:
            params["fq"] = fq
        return request("/select", params=params)["response"]["numFound"]

    def range_for(key, day_from, day_to):
        base = cf.key_hash48(key) << 16
        return "attributeHashDay:[%d TO %d]" % (cf.to_signed64(base + day_from), cf.to_signed64(base + day_to))

    check("query: domain (subdomains included) + time range", count(fq=range_for("S:(pt,fccn", day - 1, day + 1)) == 1)
    check("query: exact host + time range", count(fq=range_for("E:(pt,fccn,filesender,)", day, day)) == 1)
    check("query: exact host of the parent domain does not match the subdomain", count(fq=range_for("E:(pt,fccn,)", 0, 65535)) == 0)
    check("query: collection + time range outside the capture day", count(fq=range_for("C:AWP12", day + 1, day + 30)) == 0)
    check("query: collection + time range", count(fq=range_for("C:EAWP10-2", cf.day_number("20091231000000"), cf.day_number("20100102000000"))) == 1)
    check("query: url + time range (term range)", count(fq='surtTimestampCollection:["(pt,fccn,filesender,)/something 20150101000000" TO "(pt,fccn,filesender,)/something 20151231235959~"]') == 1)
    check("query: url + exact timestamp (reverse lookup, prefix)", count(fq='{!prefix f=surtTimestampCollection}(pt,fccn,filesender,)/something 20150402101530 ') == 1)
    check("query: time range", count(fq="capturedTimestamps:[2010-01-01T00:00:00Z TO 2010-12-31T23:59:59Z]") == 1)
    check("query: domain alone, exact host", count(fq='surtDomains:"(pt,fccn,filesender,)"') == 1)
    check("query: domain alone, host and subdomains", count(fq='surtDomains:"(pt,fccn"') == 1)
    check("query: domain alone, exact host of a parent", count(fq='surtDomains:"(pt,fccn,)"') == 0)

    print("\n%s" % ("ALL PASSED" if failures == 0 else "%d FAILED" % failures))
    sys.exit(1 if failures else 0)


main()
