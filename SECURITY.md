# Security policy

Please report vulnerabilities privately with **Report a vulnerability** on the repository's Security
tab, not in a public issue. Include the steps to reproduce the problem and its effect.

Until version 1.0, only the latest commit on `main` receives fixes.

The areas that matter most are the crawler (SSRF, redirects, hostile pages), the admin API, and text
from crawled pages that reaches the interface or a language model.
