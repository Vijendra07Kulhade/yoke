# Security

Yoke is experimental software. Security fixes target the latest development
revision; older releases have no guaranteed maintenance window.

Please report suspected vulnerabilities through the repository's private
[GitHub vulnerability reporting](https://github.com/Vijendra07Kulhade/yoke/security/advisories/new)
when enabled. If private reporting is unavailable, open an issue requesting a
private contact without disclosing the vulnerability or sensitive data.

Include the affected revision, a synthetic reproduction and the expected trust
boundary. Do not include real credentials, private prompts or saved sessions.

Tools execute as trusted Python under the current user's permissions. Workspace
checks are application policy, not an operating-system sandbox. Explicitly chosen
remote providers receive assembled context. Review the privacy and deployment
limits in the README and lesson guides before using sensitive data.
