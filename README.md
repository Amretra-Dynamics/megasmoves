<p align="center">
  <img src="worker/windows/MegasMoves.WinUI/Assets/app.png" alt="MegasMoves logo" width="128" height="128">
</p>

<h1 align="center">Megas Moves | MegasMoves</h1>

<p align="center"><strong>Connect AI agents to the devices and tools you already own.</strong><br>
Open-source AI agent runtime · MCP · Cross-device automation · User-controlled execution</p>

<p align="center">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/github/license/Amretra-Dynamics/megasmoves"></a>
  <a href="https://github.com/Amretra-Dynamics/megasmoves/releases"><img alt="GitHub release" src="https://img.shields.io/github/v/release/Amretra-Dynamics/megasmoves?include_prereleases"></a>
  <a href="https://github.com/Amretra-Dynamics/megasmoves/discussions"><img alt="Community discussions" src="https://img.shields.io/badge/Community-Discussions-2ea44f"></a>
  <a href="https://github.com/sponsors/abhinavmusrif"><img alt="Sponsor on GitHub" src="https://img.shields.io/badge/Sponsor-GitHub%20Sponsors-ea4aaa?logo=githubsponsors&logoColor=white"></a>
</p>

<p align="center">
  <a href="https://megasmoves.io/">Website</a> ·
  <a href="https://megasmoves.io/download/">Downloads</a> ·
  <a href="https://megasmoves.io/docs/getting-started/">Quick start</a> ·
  <a href="https://megasmoves.io/docs/cli-reference/">MCP / CLI</a> ·
  <a href="https://github.com/Amretra-Dynamics/megasmoves/discussions">Community</a>
</p>

MegasMoves (also called **Megas Moves**) is an open-source **AI agent infrastructure** and developer automation runtime from Amretra Dynamics. Its SI agent platform connects compatible agents to local tools, trusted workspaces, browsers and devices through the **Model Context Protocol (MCP)**, with explicit permissions and observable execution.

Instead of treating a user's computer as an unrestricted execution environment, MegasMoves provides scoped capabilities and local operator controls.

> **Project status:** Active engineering preview. Supported capabilities, installation requirements and release readiness differ by platform. Check the documentation and release notes before relying on an integration.

## What can you do with Megas Moves?

| Use case | How MegasMoves helps |
| --- | --- |
| AI-assisted development | Inspect approved workspaces, processes, logs and local development services. |
| Browser automation | Operate explicitly enabled Chrome tabs or dedicated browser sessions through controlled interfaces. |
| Cross-device workflows | Connect supported native device operators to compatible agents. |
| MCP integrations | Expose typed capabilities for local tools, terminals and application workflows. |
| Work continuity | Organize actions, tasks, scoped file references and handoffs. |

## How it works

```mermaid
flowchart LR
    A["Compatible AI agent / MCP client"] --> B["MegasMCP"]
    B --> C["Local runtime and permission checks"]
    C --> D["Native device operators"]
    C --> E["Browser connector"]
    C --> F["Local tools and workspaces"]
    D --> G["Windows / Linux / macOS / Android"]
```

Conceptual architecture; platform capabilities and transport options vary. The runtime is designed around bounded, observable operations and user-authorized device access.

## Start exploring

1. Choose a supported build from [Downloads](https://megasmoves.io/download/).
2. Follow the [getting started guide](https://megasmoves.io/docs/getting-started/) for your device.
3. Explore the [MCP and CLI documentation](https://megasmoves.io/docs/cli-reference/) or [local Sign in with ChatGPT guide](docs/sign-in-with-chatgpt-local.md).
4. Share feedback in [GitHub Discussions](https://github.com/Amretra-Dynamics/megasmoves/discussions) or report reproducible issues.

**Connect with the community:** [Telegram](https://t.me/megasmovesSI) · [X](https://x.com/MegasMoves) · [Contributing guide](CONTRIBUTING.md) · [Security policy](SECURITY.md).

## Architecture

The MegasMoves system spans several layers:

| Layer | Architecture |
| --- | --- |
| **Megas runtime** | Python application and capability orchestration |
| **MegasMCP** | Typed MCP transport and operator interfaces |
| **Megas Browser** | Dedicated Chromium/Playwright operation, session state and approval boundaries |
| **Native desktop** | WinUI 3 on Windows, Swift on macOS, GTK/C++ on Linux |
| **Megas Actions** | Action grouping, local task records and scoped file/folder references |
| **Native execution** | C++ runtime boundary and platform bridges |
| **Android** | Kotlin application and mobile-device surface |

## Chrome browser connector

MegasMoves includes an opt-in Manifest V3 Chrome extension for controlling explicitly enabled tabs in an existing Chrome window. Unlike the dedicated Megas Browser, the extension uses a local native-messaging host and grants access one tab at a time. See [Chrome connector installation and safety](extension/chrome/README.md). It is currently a source-installed engineering preview.

## Developer interface

The CLI entrypoint is **`megas`**. The Python distribution uses the name **`megasmoves`**.

```sh
pip install https://megasmoves.io/downloads/megasmoves-0.5.0-py3-none-any.whl
megas connect
```

The published Python package provides the `megas` command. On Windows it delegates
to the same installed MegasMoves application, installing it on first use if needed.
The short `pip install megasmoves` command is pending PyPI publication.

Visit [Downloads](https://megasmoves.io/download/) for native installation commands,
preview Windows/Android downloads, retained macOS/Linux CLI builds, versions and
checksums. These preview artifacts are not a signed production release.

Website updates are built locally and published using the
[website deployment guide](.github/WEBSITE_DEPLOYMENT.md).

## Engineering principles

MegasMoves uses typed capability contracts, local permissions and bounded operations to give agents access to software tools and devices. The system includes source-level separation between operation requests, transport, runtime state, native device bridges, and the services that execute them.

The codebase is organized under `worker/` for Megas runtime and native desktop components, with additional product surfaces maintained as part of the overall system architecture.

## Support MegasMoves

Help build a more reliable, user-controlled foundation for AI agents across devices. Sponsorship helps sustain the open-source runtime and its development, including:

- Native integrations and compatibility across Windows, Linux, macOS and Android.
- Real-device testing, regression tests, and release reliability.
- Security reviews, permission boundaries, documentation and contributor tooling.

[**♡ Become a sponsor**](https://github.com/sponsors/abhinavmusrif) · [Report an issue or contribute](https://github.com/Amretra-Dynamics/megasmoves/issues)

One-time and monthly contributions are welcome. Sponsorship is voluntary support for the maintainer's open-source work, not a purchase of a commercial plan or a guarantee of features or support. If financial support isn't an option, feedback, bug reports and contributions are equally welcome.

## Get involved

Try the preview, share your experience, report reproducible bugs, or contribute improvements through the [contributing guide](CONTRIBUTING.md). For sensitive security findings, follow the [security policy](SECURITY.md). If this project is useful to you, a GitHub star helps other developers discover it.

## Project

- **Company:** Amretra Dynamics
- **Product:** MegasMoves
- **Interface:** `megas`
- **License:** [MIT](LICENSE)
- **Security:** [Security policy](SECURITY.md)

© Amretra Dynamics.
