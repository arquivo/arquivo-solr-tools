# Local development of the pages collection (everything runs in Docker)

```bash
# Solr 9.6.1 with the Nashorn engine update-script.js needs
docker build --build-arg SOLR_VERSION=9.6.1 --target arquivo-solr -t arquivo-solr:9.6.1 ../../solr
docker compose up -d                      # core "pages", from ../init/solr-configset/pages; network "pages-dev"
# after editing the configset: docker compose down -v && docker compose up -d

# tests of update-script.js and of the capture queries
docker run --rm --network pages-dev -v "$PWD":/w -w /w python:3.12-slim python test_update_script.py

# test vectors shared with the indexer and the API (../capture-fields-test-vectors.json)
docker run --rm -v "$PWD":/w -w /w python:3.12-slim python capture_fields.py > ../capture-fields-test-vectors.json

# index WARCs with the indexer (image-and-page-search-indexing, scripts/local-text-dump.sh), then post the JSONL
docker run --rm --network pages-dev -v "$PWD":/w -v /path/to/out:/data -w /w python:3.12-slim \
    python post_jsonl.py /data/roteiro.jsonl

# a synthetic second crawl (another collection, 10 years later, on a subdomain) to exercise merges and correlation
python make_second_crawl.py /data/roteiro.jsonl /data/roteiroB.jsonl RoteiroB 3     # in the same kind of container
# test_api_queries.py then checks the page-search-api (SEARCHPAGES_TEXTSEARCH_SERVICE_BEAN=solr, ..._SOLR_LINK=http://solr:8983/solr/<core>)
```
