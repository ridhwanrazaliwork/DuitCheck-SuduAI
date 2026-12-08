"""The 6 DuitCheck tools.

Every tool returns the same shape so the graph can branch on it:

    {"ok": True,  "tool": ..., "data": ..., "source": ..., "cached": bool}
    {"ok": False, "tool": ..., "error": ..., "source": ...}

Tools never raise. A failure is a value the graph can route on.
"""

import csv
import hashlib
import inspect
import io
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import config

UA = {"User-Agent": "DuitCheck/0.1 (student project)"}
BNM_CSV = "https://data.bnm.gov.my/dataset/{id}.csv"
BNM_API = "https://api.bnm.gov.my"  # future: needs Authorization: Bearer kijang_...
DATAGOVMY = "https://api.data.gov.my/data-catalogue"

CACHE_DIR = config.CACHE_DIR
KNOWLEDGE_DIR = config.KNOWLEDGE_DIR
LOG_DIR = config.LOG_DIR
FRESH = config.FRESH


def _key(tool, args):
    raw = json.dumps({"tool": tool, "args": args}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def _cache_path(tool, args, ext="json"):
    return CACHE_DIR / f"{tool}_{_key(tool, args)}.{ext}"


def _log_error(record):
    record = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **record}
    with (LOG_DIR / "errors.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def ok(tool, data, source=None, cached=False, **extra):
    return {"ok": True, "tool": tool, "data": data, "source": source, "cached": cached, **extra}


def err(tool, error, source=None, **extra):
    _log_error({"tool": tool, "error": str(error), "source": source})
    return {"ok": False, "tool": tool, "error": str(error), "source": source, **extra}


def _get(url, headers=None, timeout=60):
    h = dict(UA)
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        return r.status, r.headers.get("Content-Type", ""), body


# --------------------------------------------------------------------------- #
# 1. get_bnm_dataset
# --------------------------------------------------------------------------- #
def get_bnm_dataset(dataset_id, source="csv", max_rows=None):
    """Fetch a BNM dataset. Default: keyless CSV download."""
    tool = "get_bnm_dataset"
    args = {"dataset_id": dataset_id, "source": source}
    cache = _cache_path(tool, args, "csv" if source == "csv" else "json")

    if cache.exists() and not FRESH:
        text = cache.read_text(encoding="utf-8")
        rows = list(csv.DictReader(io.StringIO(text))) if source == "csv" else json.loads(text)
        return ok(
            tool,
            _bnm_payload(dataset_id, rows, text if source == "csv" else None),
            source=_bnm_source(dataset_id, source),
            cached=True,
        )

    try:
        if source == "csv":
            url = BNM_CSV.format(id=dataset_id)
            status, ctype, body = _get(url)
            text = body.decode("utf-8", "replace")
            cache.write_text(text, encoding="utf-8")
            rows = list(csv.DictReader(io.StringIO(text)))
            data = _bnm_payload(dataset_id, rows, text)
            if max_rows:
                data["rows"] = data["rows"][:max_rows]
                data["truncated_to"] = max_rows
            return ok(tool, data, source={"kind": "bnm_csv", "url": url})

        if source == "api":
            # FUTURE: BNM OpenAPI v2. Same data, needs token.
            #   GET https://api.bnm.gov.my/v2/...
            #   Header: Authorization: Bearer <kijang_...>
            token = os.getenv("BNM_API_TOKEN")
            if not token:
                return err(
                    tool,
                    "BNM_API_TOKEN not set (API mode is a future option; use source='csv')",
                    source={"kind": "bnm_api", "base": BNM_API},
                )
            return err(
                tool,
                "BNM API mode not implemented yet; use source='csv'",
                source={"kind": "bnm_api", "base": BNM_API},
            )

        return err(tool, f"unknown source {source!r}; use 'csv' or 'api'")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:300]
        return err(tool, f"HTTP {e.code} {e.reason}: {body}", source={"kind": "bnm_" + source, "id": dataset_id})
    except Exception as e:
        return err(tool, f"{type(e).__name__}: {e}", source={"kind": "bnm_" + source, "id": dataset_id})


def _bnm_source(dataset_id, source):
    if source == "csv":
        return {"kind": "bnm_csv", "url": BNM_CSV.format(id=dataset_id)}
    return {"kind": "bnm_api", "base": BNM_API, "id": dataset_id}


def _bnm_payload(dataset_id, rows, text=None):
    dates = [r.get("date") for r in rows if r.get("date")]
    payload = {
        "dataset_id": dataset_id,
        "row_count": len(rows),
        "columns": list(rows[0].keys()) if rows else [],
        "date_min": min(dates) if dates else None,
        "date_max": max(dates) if dates else None,
        "rows": rows,
    }
    if text is not None:
        payload["bytes"] = len(text.encode("utf-8"))
    return payload


# --------------------------------------------------------------------------- #
# 2. get_prices
# --------------------------------------------------------------------------- #
def get_prices(dataset="cpi_headline", division="overall", series_type="level", limit=5000, latest_n=None):
    """Fetch CPI or fuel prices from data.gov.my and filter to a clean series."""
    tool = "get_prices"
    args = {"dataset": dataset, "division": division, "series_type": series_type, "limit": limit}
    cache = _cache_path(tool, args)

    if cache.exists() and not FRESH:
        payload = json.loads(cache.read_text(encoding="utf-8"))
        return ok(
            tool,
            _price_payload(dataset, payload, division, series_type, latest_n),
            source={"kind": "data.gov.my", "url": DATAGOVMY, "id": dataset},
            cached=True,
        )

    try:
        url = DATAGOVMY + "?" + urllib.parse.urlencode({"id": dataset, "limit": limit, "sort": "-date"})
        status, ctype, body = _get(url)
        payload = json.loads(body.decode("utf-8", "replace"))
        if isinstance(payload, dict) and payload.get("status_code") and payload["status_code"] >= 400:
            return err(tool, f"API error: {payload}", source={"kind": "data.gov.my", "id": dataset})
        cache.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return ok(
            tool,
            _price_payload(dataset, payload, division, series_type, latest_n),
            source={"kind": "data.gov.my", "url": DATAGOVMY, "id": dataset},
        )
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:300]
        return err(tool, f"HTTP {e.code} {e.reason}: {body}", source={"kind": "data.gov.my", "id": dataset})
    except Exception as e:
        return err(tool, f"{type(e).__name__}: {e}", source={"kind": "data.gov.my", "id": dataset})


def _price_payload(dataset, rows, division, series_type, latest_n):
    rows = list(rows)
    filtered = rows
    note = None
    if dataset == "cpi_headline":
        filtered = [r for r in rows if r.get("division") == division]
        filtered.sort(key=lambda r: r.get("date", ""))
        note = f"filtered to division='{division}' from {len(rows)} rows"
    elif dataset == "fuelprice":
        filtered = [r for r in rows if r.get("series_type") == series_type]
        note = f"filtered to series_type='{series_type}' from {len(rows)} rows"
    if latest_n:
        filtered = filtered[-latest_n:] if dataset == "cpi_headline" else filtered[:latest_n]
    return {
        "dataset": dataset,
        "row_count_raw": len(rows),
        "row_count_filtered": len(filtered),
        "note": note,
        "rows": filtered,
    }


# --------------------------------------------------------------------------- #
# 3. loan_calculator
# --------------------------------------------------------------------------- #
def loan_calculator(principal, annual_rate_pct, years=30, rate_bump_pct=0.25, assumptions=None):
    """Mortgage/loan instalment. Pure maths, no API."""
    tool = "loan_calculator"
    try:
        P = float(principal)
        rate = float(annual_rate_pct)
        n = int(years * 12)
        if P <= 0 or rate <= 0 or n <= 0:
            return err(tool, "principal, rate, years must be > 0")

        def instalment(r_pct):
            r = r_pct / 100 / 12
            return P * r / (1 - (1 + r) ** -n)

        monthly = instalment(rate)
        bumped = instalment(rate + float(rate_bump_pct))
        data = {
            "principal_rm": P,
            "annual_rate_pct": round(rate, 4),
            "years": years,
            "months": n,
            "monthly_rm": round(monthly, 2),
            "total_paid_rm": round(monthly * n, 2),
            "total_interest_rm": round(monthly * n - P, 2),
            "rate_bump_pct": float(rate_bump_pct),
            "bumped_rate_pct": round(rate + float(rate_bump_pct), 4),
            "bumped_monthly_rm": round(bumped, 2),
            "bumped_delta_rm": round(bumped - monthly, 2),
            "assumptions": assumptions or [],
        }
        return ok(tool, data, source={"kind": "formula", "name": "amortisation"})
    except Exception as e:
        return err(tool, f"{type(e).__name__}: {e}")


# --------------------------------------------------------------------------- #
# 4. cagr
# --------------------------------------------------------------------------- #
def cagr(series, value_key="value", date_key="date", start_date=None, end_date=None):
    """Compound annual growth rate. series = list of dicts with date/value."""
    tool = "cagr"
    try:
        rows = [r for r in series if r.get(date_key) and r.get(value_key) is not None]
        rows.sort(key=lambda r: r[date_key])
        if start_date:
            rows = [r for r in rows if r[date_key] >= start_date]
        if end_date:
            rows = [r for r in rows if r[date_key] <= end_date]
        if len(rows) < 2:
            return err(tool, "need at least 2 data points")

        first, last = rows[0], rows[-1]
        v0, v1 = float(first[value_key]), float(last[value_key])
        if v0 <= 0:
            return err(tool, "start value must be > 0")

        def year_frac(d):
            return int(d[:4]) + (int(d[5:7]) - 1) / 12 + (int(d[8:10]) - 1) / 365

        years = year_frac(last[date_key]) - year_frac(first[date_key])
        if years <= 0:
            return err(tool, "end date must be after start date")

        growth = (v1 / v0) ** (1 / years) - 1
        data = {
            "start_date": first[date_key],
            "end_date": last[date_key],
            "start_value": v0,
            "end_value": v1,
            "years": round(years, 2),
            "total_return_pct": round((v1 / v0 - 1) * 100, 2),
            "cagr_pct": round(growth * 100, 4),
            "points_used": len(rows),
        }
        return ok(tool, data, source={"kind": "formula", "name": "CAGR"})
    except Exception as e:
        return err(tool, f"{type(e).__name__}: {e}")


# --------------------------------------------------------------------------- #
# 5. read_source
# --------------------------------------------------------------------------- #
def read_source(url, max_chars=4000):
    """Fetch a URL via Jina Reader and return readable text."""
    tool = "read_source"
    args = {"url": url, "max_chars": max_chars}
    cache = _cache_path(tool, args, "txt")
    jina_url = "https://r.jina.ai/" + url

    if cache.exists() and not FRESH:
        text = cache.read_text(encoding="utf-8")
        return ok(
            tool,
            {"url": url, "full_chars": len(text), "text": text[:max_chars], "truncated": len(text) > max_chars},
            source={"kind": "jina", "url": jina_url},
            cached=True,
        )

    try:
        status, ctype, body = _get(jina_url, headers={"Accept": "text/plain"}, timeout=90)
        text = body.decode("utf-8", "replace")
        cache.write_text(text, encoding="utf-8")
        return ok(
            tool,
            {
                "url": url,
                "full_chars": len(text),
                "returned_chars": min(len(text), max_chars),
                "truncated": len(text) > max_chars,
                "text": text[:max_chars],
            },
            source={"kind": "jina", "url": jina_url},
        )
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:200]
        return err(tool, f"HTTP {e.code} {e.reason}: {body}", source={"kind": "jina", "url": jina_url})
    except Exception as e:
        return err(tool, f"{type(e).__name__}: {e}", source={"kind": "jina", "url": jina_url})


# --------------------------------------------------------------------------- #
# 6. explain_concept (BM25 over knowledge/*.md)
# --------------------------------------------------------------------------- #
def _tokenise(text):
    return re.findall(r"[a-z0-9%]+", text.lower())


class TinyBM25:
    """Minimal BM25 for a tiny corpus. No external dependency."""

    def __init__(self, docs_tokens, k1=1.5, b=0.75):
        self.docs = docs_tokens
        self.k1 = k1
        self.b = b
        self.N = len(docs_tokens)
        self.avgdl = sum(len(d) for d in docs_tokens) / max(1, self.N)
        self.df = {}
        for doc in docs_tokens:
            for t in set(doc):
                self.df[t] = self.df.get(t, 0) + 1

    def score(self, query_tokens):
        scores = [0.0] * self.N
        for t in query_tokens:
            df = self.df.get(t)
            if not df:
                continue
            idf = math.log(1 + (self.N - df + 0.5) / (df + 0.5))
            for i, doc in enumerate(self.docs):
                tf = doc.count(t)
                if tf == 0:
                    continue
                denom = tf + self.k1 * (1 - self.b + self.b * len(doc) / self.avgdl)
                scores[i] += idf * (tf * (self.k1 + 1)) / denom
        return scores


def _load_knowledge():
    docs = []
    for p in sorted(KNOWLEDGE_DIR.glob("*.md")):
        text = p.read_text(encoding="utf-8")
        docs.append({"name": p.stem, "path": str(p), "text": text, "tokens": _tokenise(text)})
    return docs


_KB = _load_knowledge()
_BM25 = TinyBM25([d["tokens"] for d in _KB]) if _KB else None


def explain_concept(query, top_k=2, max_chars=900):
    """Local doc retrieval over knowledge/*.md using BM25."""
    tool = "explain_concept"
    try:
        if not _KB or _BM25 is None:
            return err(tool, "knowledge base is empty")
        qtok = _tokenise(query)
        scores = _BM25.score(qtok)
        ranked = sorted(range(len(_KB)), key=lambda i: scores[i], reverse=True)
        hits = []
        for i in ranked[:top_k]:
            if scores[i] <= 0:
                continue
            doc = _KB[i]
            hits.append(
                {
                    "name": doc["name"],
                    "score": round(scores[i], 4),
                    "path": doc["path"],
                    "excerpt": doc["text"][:max_chars],
                }
            )
        return ok(
            tool,
            {"query": query, "hits": hits, "top_k": top_k},
            source={"kind": "local_kb", "dir": str(KNOWLEDGE_DIR), "docs": len(_KB)},
        )
    except Exception as e:
        return err(tool, f"{type(e).__name__}: {e}")


# --------------------------------------------------------------------------- #
# Registry + dispatch
# --------------------------------------------------------------------------- #
TOOL_REGISTRY = {
    "get_bnm_dataset": get_bnm_dataset,
    "get_prices": get_prices,
    "loan_calculator": loan_calculator,
    "cagr": cagr,
    "read_source": read_source,
    "explain_concept": explain_concept,
}

TOOL_SCHEMAS = [
    {
        "name": "get_bnm_dataset",
        "description": "Fetch a Bank Negara Malaysia dataset by id (CSV, keyless). OPR, interest rates, gold, household loans.",
        "parameters": {
            "type": "object",
            "properties": {
                "dataset_id": {
                    "type": "string",
                    "description": "opr_decisions | interest_rates_monthly | kijang_emas_daily | household_loans_purpose_monthly",
                },
                "source": {"type": "string", "enum": ["csv", "api"], "default": "csv"},
            },
            "required": ["dataset_id"],
        },
    },
    {
        "name": "get_prices",
        "description": "Fetch CPI or fuel prices from data.gov.my and filter to a clean series.",
        "parameters": {
            "type": "object",
            "properties": {
                "dataset": {"type": "string", "enum": ["cpi_headline", "fuelprice"]},
                "division": {"type": "string", "default": "overall"},
                "series_type": {"type": "string", "default": "level"},
                "latest_n": {"type": "integer"},
            },
            "required": ["dataset"],
        },
    },
    {
        "name": "loan_calculator",
        "description": "Monthly loan instalment, total interest, and a +rate sensitivity.",
        "parameters": {
            "type": "object",
            "properties": {
                "principal": {"type": "number"},
                "annual_rate_pct": {"type": "number"},
                "years": {"type": "number", "default": 30},
                "rate_bump_pct": {"type": "number", "default": 0.25},
                "assumptions": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["principal", "annual_rate_pct"],
        },
    },
    {
        "name": "cagr",
        "description": "Compound annual growth rate from a date/value series.",
        "parameters": {
            "type": "object",
            "properties": {
                "series": {"type": "array", "items": {"type": "object"}},
                "value_key": {"type": "string", "default": "value"},
                "date_key": {"type": "string", "default": "date"},
            },
            "required": ["series"],
        },
    },
    {
        "name": "read_source",
        "description": "Read a web page as text via Jina Reader.",
        "parameters": {
            "type": "object",
            "properties": {"url": {"type": "string"}, "max_chars": {"type": "integer", "default": 4000}},
            "required": ["url"],
        },
    },
    {
        "name": "explain_concept",
        "description": "Retrieve an explanation from the local knowledge base (OPR, BR/BLR, CPI, DSR, etc.).",
        "parameters": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "top_k": {"type": "integer", "default": 2}},
            "required": ["query"],
        },
    },
]


def call_tool(name, **kwargs):
    """Dispatch a tool call by name. Never raises.

    LLM tool calls sometimes use a different key (`id` vs `dataset_id`) or add
    an extra field. We drop unknown keys and let each tool validate its own.
    """
    fn = TOOL_REGISTRY.get(name)
    if not fn:
        return err(name, f"unknown tool {name!r}. available: {sorted(TOOL_REGISTRY)}")

    sig = inspect.signature(fn)
    allowed = set(sig.parameters)
    kwargs = {k: v for k, v in kwargs.items() if k in allowed}

    t0 = time.time()
    try:
        result = fn(**kwargs)
    except TypeError as e:  # bad/missing arguments
        return err(name, f"bad arguments: {e}")
    except Exception as e:  # noqa: BLE001 - tools must never raise
        return err(name, f"{type(e).__name__}: {e}")
    result["latency_ms"] = round((time.time() - t0) * 1000, 1)
    return result
