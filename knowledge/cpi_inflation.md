# CPI and inflation (Malaysia)

The Consumer Price Index (CPI) measures the average change in prices of a fixed basket of goods and services. Source: Department of Statistics Malaysia (DOSM), published via data.gov.my.

- Dataset: `cpi_headline` (date, index, division). `division == "overall"` is the headline series.
- Year-on-year inflation = (index_this_month / index_same_month_last_year - 1) * 100%.
- Divisions include food, housing, transport, etc. "Overall" must be filtered explicitly; mixing divisions gives nonsense.
- Real vs nominal: if salary rises 2% but inflation is 3%, purchasing power falls about 1%.
- CPI is an average; individual spending patterns differ.
