# dataeuropa (Python)
Client for data.europa.eu. Documentation: https://randsley.github.io/dataeuropa/python/ · cross-language overview (Python, Julia, R): https://github.com/randsley/dataeuropa

`pip install "dataeuropa[pandas]"`. pandas is required for data frames and for `load_distribution`; without it (`pip install dataeuropa`), the other functions return lists of dicts.

From a checkout: `pip install -e ".[test]"` · tests: `pytest` (live tests are marked `live`; skip with `-m "not live"`).
