# VeriGym architecture

VeriGym evaluates software maintenance runs against seeded, disposable benchmark environments. The repository starts with VG001, a PostgreSQL query-amplification task with independently generated read workloads.

## Control, execution, and evidence

```mermaid
flowchart TD
    client["Research UI and CLI"] --> api["FastAPI"]
    api --> pg["PostgreSQL runs and events"]
    pg --> worker["Execution worker"]
    pg --> redis["Redis dispatch and streaming"]
    redis --> worker
    worker --> broker["Authenticated runner broker"]
    broker --> sandbox["Per-run Docker sandbox"]
    broker --> captures["Immutable state artifacts"]
    worker --> verifier["Independent verifier"]
    captures --> verifier
    verifier --> qc["QC and reward"]
    qc --> pg
```

The API authorizes each project operation. PostgreSQL commits run admission and append-only events. Redis carries bounded notifications. Workers recover authoritative work and history from PostgreSQL. Ordering is per run. Retrying a dispatch is safe, while replaying an uncertain environment mutation requires a new verified environment.

The broker owns the daemon connection and maps published task identifiers to a fixed image, sidecars, and tool policy. Tool arguments never choose daemon options, host paths, image names, or network endpoints. Model adapters run outside the sandbox. A separate verifier drives black-box checks and reads frozen evidence through trusted adapters.

Canonical state and reward calculations are deterministic for the same versioned inputs. The event integrity chain includes timestamps and identities. A semantic fingerprint projects out operational metadata. Reconstructing a stored timeline uses existing records. Full environment replay is a separate task capability.

## Run lifecycle

The success path is queued → provisioning → running → freezing → verifying → auditing → completed. Cancellation is available during queueing, provisioning, and running. Execution can time out in the running phase. Cleanup has a separate state. A completed run records functional outcome, integrity outcome, QC disposition, evidence references, and any eligible reward together.

## Deployment layout

Use a dedicated Linux runner host or disposable VM. The API, database, and queue have no Docker socket. Database jobs use short transactions and per-run fencing. Large immutable evidence stays in content-addressed storage. Public hosting of untrusted code requires a hardened runtime and independently validated host isolation. Docker Desktop is a development environment.

## Decisions

- Store job intent and results in PostgreSQL so notification loss cannot erase a run.
- Keep provider credentials in worker configuration and keep private manifests in verifier configuration.
- Keep integrity formatting independent of provider randomness, wall-clock benchmarks, and machine scheduling.
- Development reference fixtures are public and must carry a development split label.
