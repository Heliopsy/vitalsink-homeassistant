# AGENTS.md

Home Assistant integration that sends chosen data to a vitalsink server. **Early.** Never describe planned behaviour as working.

## Read when relevant

- `openspec/changes/`: what to build, and why it is so
- [Generic format](https://github.com/Heliopsy/vitalsink/blob/main/docs/generic-format.md) of vitalsink

## Rules

1. Spec, then test, then code. Above a test: `# spec: <capability>/<requirement>`.
2. Never log health values, the token or the address. Diagnostics list what goes in, never what to leave out.
3. Contact only the configured address. No telemetry.
4. `metrics`, `counters`, `measurements`, `sessions` and `model` are plain Python: no Home Assistant, no clock. Live data and history use the same code and give the same ids.
5. The same record keeps its id. vitalsink replaces it then.
6. A known device is a file in `presets/`, not code. Read the source of its integration, and note the version.
7. Every text in `en.json` and `bg.json`. Short words for people who are not technical.
8. Synthetic data only. Rootless Podman only, remove what you started.
9. Run `just check` before a commit, `just e2e` before a release.

## Style

Conventional Commits. Short, plain English. Comment why, not what. Smallest change that works.
