# Privacy Policy

**Effective Date:** December 2026  
**Project:** Dokkan-Scouter  
**Maintainer:** SolaneHub  

---

## 1. Overview
This Privacy Policy outlines how **Dokkan-Scouter** ("the Software") interacts with your system, connected Android devices, and external public APIs. We are committed to complete privacy and transparency.

## 2. Zero Data Collection & Storage
- **No Personal Data Collected**: The Software does **not** collect, store, transmit, or harvest any personal information, credentials, Dokkan Battle account transfer codes, passwords, or personal files.
- **No External Telemetry or Tracking**: The Software does not include third-party tracking scripts, analytics libraries, or telemetry beacons.
- **Local Execution & Storage**: All computer vision detection, ADB communication, template matching, team solving, and box data (`user_box.json`, `ownership.json`, `settings.yaml`) remain strictly on your local computer. In the Web App, user preferences and box state are stored locally in your browser (`localStorage`).

## 3. Communication with ADB & Android Devices
The Software communicates exclusively with your locally connected Android device or local emulator instances via standard Android Debug Bridge (ADB) loopback sockets (`127.0.0.1:5555`, etc.) or USB debug tunnels.
- Screen capture buffers (`screencap`) are processed in volatile memory for UI state detection and immediately discarded.
- No screenshots or game assets are uploaded to any external server.

## 4. Public Metadata & Update Checks
When explicitly triggered or needed for caching/team solving, the Software performs read-only HTTP requests solely against public resources:
- **Card & Event Metadata**: Public game metadata endpoints (DokkanDB / DokkanInfo) are queried to retrieve unit, event, and stage information and cache it locally.
- **GitHub Releases**: Update checks query the public GitHub REST API (`https://api.github.com/repos/SolaneHub/Dokkan-Scouter/releases/latest`) solely to compare the local version string against the latest published release tag.

No user identifiers, account credentials, or machine fingerprints are transmitted.

## 5. Contact & Questions
For any questions regarding this policy or the software's privacy architecture, please open an issue or inquiry on the official repository:  
[GitHub Repository - SolaneHub/Dokkan-Scouter](https://github.com/SolaneHub/Dokkan-Scouter)
