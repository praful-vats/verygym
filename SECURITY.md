# Security

Use a private test deployment on a dedicated Linux execution host. Keep the broker endpoint and daemon socket private. Configure an enforcing AppArmor profile and the limits described in [the threat model](docs/THREAT_MODEL.md). Do not expose this development build as a public code execution service.

Report security issues privately to the repository maintainer. Include the affected build, deployment topology, and a short description of the observed behavior. Remove secrets and private inputs from attachments.
