# Security

Orbit controls hardware and runs a small local server for its own window, so we take reports seriously.

* The server listens on `127.0.0.1` only, so other computers can't reach it. `--host` can open it to your network; without `--api-key` Orbit then prints a warning. Don't do that on a network you don't trust.
* Requests with a foreign `Host` or `Origin` header are rejected, so a web page in your browser can't control your monitors. Requests that change something must be JSON.
* Factory resets and switching the screen off need a confirmation.
* Orbit sends nothing over the internet.

Please report vulnerabilities privately through the repository's security advisory form rather than a public issue. We aim to respond within 7 days.
