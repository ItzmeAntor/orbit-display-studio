# Security

Orbit controls hardware and runs a local HTTP API, so we take reports seriously.

* The API binds to `127.0.0.1` by default. Exposing it on a network (`--host 0.0.0.0`) without `--api-key` prints a warning — don't do it on untrusted networks.
* Requests with a foreign `Host` or `Origin` header are rejected (DNS-rebinding / CSRF protection); write requests must be JSON.
* Destructive registers (factory resets, panel off) require explicit confirmation.
* Webhooks are only sent to URLs you configure.

Please report vulnerabilities privately through the repository's security advisory form rather than a public issue. We aim to respond within 7 days.
