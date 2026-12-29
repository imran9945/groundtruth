# Security

Please report a vulnerability privately through [GitHub's private reporting form](https://github.com/imran9945/groundtruth/security/advisories/new), not in a public issue.
Include the steps to reproduce it and what an attacker could do with it.

Only the latest version on `main` gets fixes.

Suites can only read their data. The SQL runs in an in-memory database that refuses writes, `ATTACH` and `PRAGMA`. Tokens are read from the environment and never written to a report or a saved run. Saved runs do contain every question and answer, so treat them like the data they came from.
