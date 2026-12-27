# Security Policy

## Supported Versions

Only the latest release is supported. Please update to the latest version before reporting an issue.

## Reporting a Vulnerability

This integration only reads publicly published data. It polls the six city feeds listed in [NOTICE.md](NOTICE.md) — pls-zh.ch (Zürich), data.bs.ch (Basel), stadtplan.winterthur.ch (Winterthur), parking-bern.ch (Bern), data.tg.ch (Frauenfeld) and daten.stadt.sg.ch (St. Gallen) — and, for SBB P+Rail, the station file on opentransportdata.swiss, with plain, unauthenticated GET requests over HTTPS. Those requests carry no credentials and no user data; the only thing that leaves your instance is which of the fixed feed URLs is fetched (the P+Rail file always contains every station, so your choice of stations stays local). Your home coordinates are used locally only, for the distance state of the map markers, and are never sent anywhere. The integration does not handle credentials or personal data and has no write access to any external system. If you still believe you have found a security issue (e.g. in how data is parsed or how entities are exposed), please report it privately via [GitHub Security Advisories](../../security/advisories/new) rather than opening a public issue.

For anything that is not security-sensitive (bugs, feature requests), please use the regular [Issues](../../issues) tab instead.

A voice assistant with a language model can use this integration, from Home Assistant 2026.10 on. What is asked, and the answer, then go to the model the user has chosen, which may run in a cloud. The cities and stations that are set up are named only where one of their sensors is exposed to the assistant.
