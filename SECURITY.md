# Security policy

## 01. Supported versions

No version of RONDISPLAY receives guaranteed security monitoring, patches or technical support. Reports may go unread indefinitely. There is no response or remediation deadline.

## 02. Reporting a security concern

If the repository offers **Security → Report a vulnerability**, use that private form. Include the affected version, whether you used the desktop app or web demo, the observed impact and a minimal description that uses sample data. Remove identifying details.

If the private form is unavailable, this project has no designated private reporting channel. Please keep sensitive details out of public Issues and Discussions. For a problem in a third-party component, follow that project's security policy.

For ordinary bugs without security implications, see [Feedback and forks](CONTRIBUTING.md).

## 03. Running the desktop app

- The Windows launcher requests administrator privileges for the local helper. Use a trusted distribution and keep the extracted files in a folder other users cannot modify.
- The helper listens on the local computer. Keep it local. Do not expose its port through a proxy, tunnel or network forwarding rule.
- Only open pictures from sources you trust. Close the app when you finish. If you suspect a security problem, stop using the affected build as soon as any active device write has safely completed.

## 04. Protecting personal data

The desktop app can store local paths, filenames, logs, pictures, backups and copies of badge memory. Do not attach the working folder, raw logs, memory dumps, credentials or personal images to reports. Check screenshots for usernames and paths.

The standalone demo processes pictures in browser memory. Its simulated device controls do not require administrator permission or a USB connection.
