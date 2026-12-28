# Security Policy

## Supported Versions

| Component | Supported |
| :--- | :--- |
| Desktop (`v5.x`) | :white_check_mark: (latest release only) |
| Web (`v1.x`) | :white_check_mark: (latest release only) |
| Older major versions | :x: |

We strongly advise all users to always run the latest release available on [GitHub Releases](https://github.com/SolaneHub/Dokkan-Scouter/releases).

---

## Binary Integrity & Antivirus Transparency

All release archives published under GitHub Releases undergo automated verification:
1. **Isolated GitHub Actions Runners**: Archives are built in clean, isolated GitHub Actions virtual machines for both **Windows** and **macOS**.
2. **Cryptographic Checksums**: Every release publishes a `SHA256SUMS.txt` file containing the SHA-256 hash of each compiled archive.
3. **Sigstore Build Provenance**: GitHub Artifact Attestation links every release artifact to its exact source commit and runner identity.
4. **VirusTotal Scans**: Release notes include VirusTotal scan links for published build artifacts.

---

## Reporting a Vulnerability

If you discover a security vulnerability or security-sensitive issue within Dokkan-Scouter, please do **NOT** open a public issue.

Instead, please report it privately:
- Through GitHub's [Private Vulnerability Reporting](https://github.com/SolaneHub/Dokkan-Scouter/security/advisories/new) feature on the repository.
- Or by contacting the maintainer directly via GitHub profile.

Reports will be acknowledged promptly and investigated as quickly as possible.
