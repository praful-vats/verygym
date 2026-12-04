# Threat model

Protected assets include host resources, unrelated runs, project artifacts, credentials, verifier inputs, and published reward evidence. Candidate code, tool results, imported traces, and model-generated requests cross trust boundaries. The API, broker, storage roles, verifier, and deployment operator are trusted.

Require an authenticated narrow broker, an approved immutable image, denied egress, a separate namespace for each run, a non-root candidate user, a read-only root filesystem, bounded writable storage, bounded process execution and output, and cleanup scoped to recorded run resources. Validate these properties on the effective Linux runtime before enabling candidate execution. Use the default Docker seccomp policy and an enforced AppArmor profile where supported. Assert effective cgroup v2 limits, especially on rootless hosts.

Public task files can be evaluated for unexpected modifications. Private inputs and expected answers stay outside the candidate's workspace. Candidate responses supply observations. Trusted checks own invariants and conclusions. Treat archive members as untrusted data and verify artifact hashes before use.

An integrity chain requires a trusted root. A compromised daemon, host kernel, verifier, or administrator can compromise the evaluation. Docker's runtime security documentation describes the relevant trust and configuration considerations. [Docker Engine security](https://docs.docker.com/engine/security/) · [Rootless mode](https://docs.docker.com/engine/security/rootless/)
