# Security policy

The installer runs as root. It edits the Pi's boot files (`cmdline.txt`, `config.txt`), rebuilds the initramfs and installs systemd services that run as root. So a bug here can matter more than its size suggests.

## Reporting a problem

Please **don't open a public issue** for a security problem. Report it privately instead: on this repository's **Security** tab, choose **Report a vulnerability**. Only the maintainer sees the report.

Helpful details: what's affected, how to reproduce it, and the version (`sudo 240mp-splash-install --status`).

This is a hobby project maintained in spare time, so replies are best effort. I'll aim to acknowledge a report within a week and to agree on a fix and disclosure with you.

## Supported versions

Only the latest release, including the current beta before v1.0.0, gets fixes.

## Out of scope

240-MP itself is a separate project; report its problems to [240-MP](https://github.com/anthonycaccese/240-MP).
