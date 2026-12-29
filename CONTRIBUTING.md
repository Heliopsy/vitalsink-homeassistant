# Contributing

The most useful help is a device: [does yours work](https://github.com/Heliopsy/vitalsink-homeassistant/issues/new?template=device.yml), or [add it](docs/presets.md).

1. Open an issue before larger work.
2. Changes in behaviour start as an [OpenSpec](https://openspec.dev) change in `openspec/`. Each scenario needs a test.
3. Run `uv sync`, then `just check`.
4. `just e2e` starts a real Home Assistant and vitalsink in rootless Podman, with an invented walking pad. It takes about 8 minutes.
5. Use Conventional Commits, for example `feat: know the machines of ...`.

New texts go into `en.json` and `bg.json`. If you do not speak Bulgarian, say so in the pull request.

Never post real health data, addresses, tokens or pairing codes in issues, tests or pull requests.
