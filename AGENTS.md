# AGENTS.md

Home Assistant integration that sends chosen data to a vitalsink server. One walking pad is tested for real, the rest with invented data. Never describe planned behaviour as working.

## Read when relevant

- `openspec/changes/`: what to build, and why it is so
- `docs/`: what people read. Keep it true, and say what was not tried
- [Generic format](https://github.com/Heliopsy/vitalsink/blob/main/docs/generic-format.md) of vitalsink

## Rules

1. Spec, then test, then code. Every scenario needs a test, named above it: `# spec: <capability>/<requirement>: <scenario>`.
2. Never log health values, the token or the address. Diagnostics list what goes in, never what to leave out.
3. Contact only the configured address. No telemetry.
4. `metrics`, `counters`, `measurements`, `sessions` and `model` are plain Python: no Home Assistant, no clock. Live data and history use the same code and give the same ids.
5. The same record keeps its id, also in later versions. vitalsink replaces it then.
6. What an installed version stored must stay readable. Add a fixture `tests/fixtures/stored-<version>.json` for each change of the stored data, and never edit an old one.
7. A known device is a file in `presets/`, not code. Read the source of its integration, and note the version.
8. Every text in `en.json` and `bg.json`. Short words for people who are not technical.
9. Synthetic data only. Rootless Podman only, remove what you started.
10. Run `just check` before a commit, `just e2e` before a release.

## Style

Conventional Commits. Short, plain English. Comment why, not what. Smallest change that works.
