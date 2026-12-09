"""Reference implementation of the per-capture fields of the pages collection.

The indexer (Java) and the page-search-api (Java) implement the same functions; all three are checked against
../capture-fields-test-vectors.json, which this module generates (python3 capture_fields.py > vectors.json).
The format is described in ../capture-fields-contract.md.
"""
import hashlib
import json
import sys
from datetime import date, datetime, timezone

EPOCH = date(1970, 1, 1)
MAX_DAY = (1 << 16) - 1


def host_surt(surt):
    """The host section of a SURT: everything up to and including the first ")" ("(pt,fccn,filesender,)").
    The SURT of a URL without a path has no ")" ("(pt,fccn,"): its host section is the SURT closed with ")".
    None for values that are not a SURT with a host (e.g. data: or hash: URIs)."""
    if not surt.startswith("("):
        return None
    closing = surt.find(")")
    if closing != -1:
        return surt[:closing + 1]
    return surt + ")" if surt.endswith(",") else surt + ",)"


def host_labels(host):
    """["pt", "fccn", "filesender"] for "(pt,fccn,filesender,)"."""
    return [label for label in host[1:-1].split(",") if label]


def is_ip(labels):
    return len(labels) == 4 and all(label.isdigit() for label in labels)


def domain_keys(surt):
    """Attribute keys of the host of a SURT: "S:<prefix>" for the host and its subdomains (one per ancestor with at
    least two labels), "E:<host SURT>" for exactly this host. IP addresses only get the exact key."""
    host = host_surt(surt)
    if host is None:
        return []
    labels = host_labels(host)
    keys = []
    if not is_ip(labels):
        keys += ["S:(" + ",".join(labels[:n]) for n in range(2, len(labels) + 1)]
    return keys + ["E:" + host]


def surt_domains(surt):
    """Terms of the surtDomains field: the host SURT, then each ancestor without the closing ",)" down to the TLD."""
    host = host_surt(surt)
    if host is None:
        return []
    labels = host_labels(host)
    terms = [host]
    if not is_ip(labels):
        terms += ["(" + ",".join(labels[:n]) for n in range(len(labels), 0, -1)]
    return terms


def key_hash48(key):
    """First 48 bits (big-endian) of the SHA-256 of the UTF-8 key."""
    return int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:6], "big")


def to_signed64(value):
    return value - (1 << 64) if value >= (1 << 63) else value


def attribute_value(key, day):
    """(hash48 << 16) | day, as a signed 64-bit integer."""
    return to_signed64((key_hash48(key) << 16) | day)


def day_number(timestamp):
    """Days since 1970-01-01 (UTC) of a 14 digit timestamp, or None when it does not fit in 16 bits."""
    moment = datetime.strptime(timestamp, "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    day = (moment.date() - EPOCH).days
    return day if 0 <= day <= MAX_DAY else None


def iso_timestamp(timestamp):
    return datetime.strptime(timestamp, "%Y%m%d%H%M%S").strftime("%Y-%m-%dT%H:%M:%SZ")


def attribute_values(surt, timestamp, collection):
    """attributeHashDay values of one capture, as decimal strings; empty when the day is not representable."""
    day = day_number(timestamp)
    if day is None:
        return []
    keys = domain_keys(surt) + ["C:" + collection]
    return [str(attribute_value(key, day)) for key in keys]


def capture_fields(surt, timestamp, collection):
    return {
        "surt": surt,
        "timestamp": timestamp,
        "collection": collection,
        "surtTimestampCollection": surt.replace(" ", "%20") + " " + timestamp + " " + collection,
        "capturedTimestamps": iso_timestamp(timestamp),
        "attributeHashDay": attribute_values(surt, timestamp, collection),
        "surtDomains": surt_domains(surt),
    }


def vectors():
    captures = [
        ("(pt,fccn,filesender,)/something/else", "20150402101530", "AWP12"),
        ("(pt,fccn,)/", "19961013152306", "Roteiro"),
        ("(pt,sapo,blogs,user,)/post.html", "20210615000000", "BlogsSapo2018"),
        ("(com,example,)/a%20b?c=d", "20000101000000", "EAWP10-2"),
        ("(127,0,0,1,)/", "20200229235959", "AWP50"),
        ("(localhost,)/", "20200101000000", "AWP1"),
        ("hash:sha1:ABCDEF", "20200101000000", "AWP1"),
        ("(pt,fccn,)/old", "19690101000000", "AWP1"),
        ("(pt,fccn,)/new", "21500101000000", "AWP1"),
        ("(pt,fccn,", "20100101000000", "AWP1"),
        ("(pt,fccn,filesender,", "20100101000000", "AWP1"),
        ("(pt,fccn,)/first-day", "19700101000000", "AWP1"),
        ("(pt,fccn,)/last-day", "21490606235959", "AWP1"),
    ]
    keys = ["S:(pt,fccn", "E:(pt,fccn,)", "C:AWP12", "S:(pt,sapo", "C:Roteiro", "E:(pt,sapo,blogs,user,)"]
    return {
        "description": "Test vectors for capture_fields.py and its Java ports. See capture-fields-contract.md.",
        "keyHashes": [{"key": key, "hash48": key_hash48(key), "values": {
            str(day): str(attribute_value(key, day)) for day in (0, 1, 9497, 20000, MAX_DAY)}} for key in keys],
        "captures": [capture_fields(*capture) for capture in captures],
    }


if __name__ == "__main__":
    json.dump(vectors(), sys.stdout, indent=2, ensure_ascii=False)
    sys.stdout.write("\n")
