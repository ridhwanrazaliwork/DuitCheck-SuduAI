# Fuel prices (Malaysia)

Weekly retail fuel prices are published on data.gov.my as dataset `fuelprice`.

- Fields include ron95, ron97, diesel, and subsidised variants (ron95_budi95 etc).
- series_type matters: `level` = actual pump price (RM/litre). `change_weekly` = the change from previous week. Mixing them produces nonsense (negative "prices").
- Prices are policy-sensitive (subsidies, ceiling/float). Historical comparisons should note policy regime changes.
- Useful for cost-of-living questions (transport component of household spending).
