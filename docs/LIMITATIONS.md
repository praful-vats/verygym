# Development limitations

The reference runner currently supports one scripted task. It accepts VG001 run identity and seed. The generic candidate tool broker, paid model adapters, other catalog tasks, full snapshots, replay execution, and training exports are pending.

The runner currently returns tool evidence in a batch. The API SSE endpoint streams committed events and performs ordered recovery from PostgreSQL. Per-tool live updates, resource observations and queue performance remain unverified.

The prototype uses one admitted execution slot. It compares a protected-data digest covering the benchmark's order and line rows. Further schema, permission, and service state evidence is needed for broader task claims. The current runtime preflight checks effective mounted and cgroup limits. Stress, crash, escape-resistance, database-role, and concurrency validation remain release gates.

See the build ledger for locally measured results.
