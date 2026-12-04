# Benchmark specification

The planned catalog covers VG001–VG020, including query amplification, concurrency, schema migrations, idempotency, queues, cache behavior, and session continuity. Publish a task only once a seeded initial fault, executable environment, independent checks, and reference outcome have evidence. The active build status identifies what has reached that point.

VG001 measures response correctness, keyset pagination, database query count, and protected-record conservation. Compare query growth on at least two private page sizes using PostgreSQL statement evidence. Reference repairs may join or batch associations. The rubric scores the response and observed query behavior independently of the chosen repair.
