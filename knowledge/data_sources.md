# Data sources and trust rule

Primary sources used by DuitCheck:
- Bank Negara Malaysia (BNM) Open Data: https://data.bnm.gov.my/data-catalogue (CSV/Parquet downloads, keyless). Covers OPR, interest rates, Kijang Emas, loans/financing, deposits.
- data.gov.my: https://data.gov.my (DOSM and other agencies). Covers CPI headline, fuel prices.

Trust rule: Retrieved != assumed.
- A retrieved number must carry dataset_id, URL, and as-of date.
- An assumed number (e.g. mortgage spread) must be labelled "ASSUMPTION" next to the value.
- If data is missing or a fetch fails, say so; do not guess.

Access note: BNM has an OpenAPI (v2) that requires a token (kijang_...). CSV downloads are the same published data, keyless, and return full history. CSV is the default; API is a future swap.
