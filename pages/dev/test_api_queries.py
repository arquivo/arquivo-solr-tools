"""Queries the page-search-api, served by a local Solr that holds the Roteiro crawl and a synthetic second crawl of it
(make_second_crawl.py: every third document got another capture in collection RoteiroB, ten years later, on the
subdomain blog of its host), and checks that the filters that share a capture really are tied to the same capture.

    docker run --rm --network pages-dev -v "$PWD":/w -w /w -e API=http://pagesearch-api-test:8081 python:3.12-slim \
        python test_api_queries.py
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("API", "http://pagesearch-api-test:8081")
failures = 0


def search(**params):
    params.setdefault("maxItems", 50)
    url = API + "/textsearch?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=120) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError("%s -> %s %s" % (url, error.code, error.read().decode()[:300]))


def check(name, condition, detail=""):
    global failures
    if not condition:
        failures += 1
    print(("PASS " if condition else "FAIL ") + name + ("" if condition else "  -> " + str(detail)))


def hosts(items):
    return {item["originalURL"].split("/")[2] for item in items}


def main():
    q = "internet"

    both = search(q=q)
    check("baseline: documents are found", both["estimated_nr_results"] > 0 and both["response_items"], both["estimated_nr_results"])

    # collection + time range: tied to the same capture
    wrong = search(q=q, collection="RoteiroB", **{"from": "1996", "to": "1996"})
    check("collection RoteiroB + 1996: nothing (RoteiroB captures are all in 2006)",
          wrong["estimated_nr_results"] == 0 and not wrong["response_items"] and wrong.get("omitted_nr_results") == 0,
          (wrong["estimated_nr_results"], wrong.get("omitted_nr_results")))
    right = search(q=q, collection="RoteiroB", **{"from": "2006", "to": "2006"})
    items = right["response_items"]
    check("collection RoteiroB + 2006: documents, all with a RoteiroB capture in 2006",
          items and all(i["collection"] == "RoteiroB" and i["tstamp"].startswith("2006") for i in items),
          [(i["collection"], i["tstamp"]) for i in items[:3]])
    check("collection RoteiroB + 2006: nothing was omitted", right.get("omitted_nr_results") == 0, right.get("omitted_nr_results"))
    first = search(q=q, collection="Roteiro", **{"from": "1996", "to": "1996"})
    check("collection Roteiro + 1996: documents with a Roteiro capture in 1996 (including the merged ones)",
          first["response_items"] and all(i["collection"] == "Roteiro" and i["tstamp"].startswith("1996") for i in first["response_items"])
          and first.get("omitted_nr_results") == 0, first.get("omitted_nr_results"))

    # host + time range
    wrong = search(q=q, siteSearch="geocities.com", **{"from": "2006", "to": "2006"})
    check("site geocities.com (exactly) + 2006: nothing (the 2006 captures are on a subdomain)",
          wrong["estimated_nr_results"] == 0 and not wrong["response_items"], wrong["estimated_nr_results"])
    wrong = search(q=q, siteSearch="geocities.com", **{"from": "1996", "to": "1996"})
    check("site geocities.com + 1996: documents, none omitted",
          wrong["response_items"] and wrong.get("omitted_nr_results") == 0 and all(h == "geocities.com" for h in hosts(wrong["response_items"])),
          (hosts(wrong["response_items"]), wrong.get("omitted_nr_results")))
    sub = search(q=q, siteSearch="*.geocities.com", **{"from": "2006", "to": "2006"})
    check("site *.geocities.com + 2006: documents on the subdomain, with the 2006 capture",
          sub["response_items"] and all(i["tstamp"].startswith("2006") and "blog" in i["originalURL"] for i in sub["response_items"])
          and sub.get("omitted_nr_results") == 0, [(i["tstamp"], i["originalURL"]) for i in sub["response_items"][:3]])
    sub = search(q=q, siteSearch="blog.geocities.com", **{"from": "1996", "to": "1996"})
    check("site blog.geocities.com + 1996: nothing", sub["estimated_nr_results"] == 0, sub["estimated_nr_results"])

    # combinations the index cannot tie to the same capture: the documents are omitted, and counted
    mixed = search(q=q, siteSearch="blog.geocities.com", collection="Roteiro")
    check("site blog.geocities.com + collection Roteiro: documents come back and are omitted (no capture has both)",
          not mixed["response_items"] and mixed.get("omitted_nr_results", 0) > 0,
          (len(mixed["response_items"]), mixed.get("omitted_nr_results")))

    # the same URL, different capture times
    url = search(q=q, siteSearch="https://geocities.com/athens/1809/note.html", **{"from": "1996", "to": "1996"})
    check("url + 1996: the document, with the 1996 capture", url["response_items"] and url.get("omitted_nr_results") == 0,
          (len(url["response_items"]), url.get("omitted_nr_results")))
    url = search(q=q, siteSearch="https://geocities.com/athens/1809/note.html", **{"from": "2006", "to": "2006"})
    check("url + 2006: nothing, and nothing omitted (that URL was only captured in 1996, the document has another capture in 2006)",
          not url["response_items"] and url["estimated_nr_results"] == 0 and url.get("omitted_nr_results") == 0,
          (url["estimated_nr_results"], url.get("omitted_nr_results")))

    print("\n%s" % ("ALL PASSED" if failures == 0 else "%d FAILED" % failures))
    sys.exit(1 if failures else 0)


main()
