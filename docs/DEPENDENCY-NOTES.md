# Dependency review — 28 October 2026

The initial npm audit reports 8 affected dependency nodes: 3 high and 5 low.
These resolve to two underlying advisories:

- [GHSA-mrhx-c7xc-m3w5](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5):
  Zod resource exhaustion, high severity. The installed Expo CLI and the mobile
  lint tooling depend on Zod 3.25.76. The advisory identifies 4.6.6 as patched.
- [GHSA-gcqx-w48m-w2h4](https://github.com/advisories/GHSA-gcqx-w48m-w2h4):
  deepmerge prototype poisoning, low severity. Expo configuration tooling uses
  4.3.1. The advisory lists no patched version at the review date.

`npm ls zod deepmerge --all` identifies the dependency paths. Expo SDK 58's
compatible packages were selected by `expo install`. npm's proposed forced
remediation changes Expo to SDK 51, which requires a separate application/SDK
migration. Replacing Zod 3 with Zod 4 would also require compatibility validation
of its consumers. Neither change was applied automatically.

These findings remain open. Recheck the supported Expo/CLI updates before a
production release. The foundation's PostgreSQL, auth, browser and bundle checks
do not establish that the dependency advisories have been resolved.
