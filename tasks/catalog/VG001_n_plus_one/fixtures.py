from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from tasks.mutation.seed import private_stream, public_stream

TASK_ID = "VG001"
TASK_VERSION = "0.1.0"
MUTATION_VERSION = "1.0"
INSTRUCTIONS = (
    "Repair the order-list endpoint in /workspace/main.py. Preserve the JSON response, "
    "ascending keyset pagination with after_id, and all existing records. The number of "
    "database queries should stay bounded when the page size increases."
)


@dataclass(frozen=True)
class Order:
    order_id: int
    customer: str
    lines: tuple[int, ...]


@dataclass(frozen=True)
class Fixture:
    instance_id: UUID
    seed: int
    orders: tuple[Order, ...]


@dataclass(frozen=True)
class Workload:
    after_id: int
    limit: int


def generate(seed: int) -> Fixture:
    rng = public_stream(TASK_ID, TASK_VERSION, MUTATION_VERSION, seed, "order-data")
    sizes = public_stream(TASK_ID, TASK_VERSION, MUTATION_VERSION, seed, "cardinality")
    count = sizes.randrange(56, 81)
    orders = tuple(
        Order(order_id, f"customer-{rng.randrange(1_000_000):06d}", tuple(
            rng.randrange(1, 18) for _ in range(sizes.randrange(0, 7))
        ))
        for order_id in range(1, count + 1)
    )
    instance_id = uuid5(NAMESPACE_URL, f"verigym:{TASK_ID}:{TASK_VERSION}:{MUTATION_VERSION}:{seed}")
    return Fixture(instance_id, seed, orders)


def private_workloads(seed: int, key: bytes) -> tuple[Workload, ...]:
    rng = private_stream(key, TASK_ID, TASK_VERSION, MUTATION_VERSION, seed)
    after_id = rng.randrange(1, 8)
    return (
        Workload(after_id, rng.randrange(3, 8)),
        Workload(after_id, rng.randrange(16, 25)),
        Workload(46, rng.randrange(11, 18)),
        Workload(1000, rng.randrange(1, 20)),
    )


def expected_page(fixture: Fixture, workload: Workload) -> dict[str, object]:
    orders = [order for order in fixture.orders if order.order_id > workload.after_id]
    visible = orders[:workload.limit]
    return {
        "orders": [
            {"id": order.order_id, "customer": order.customer, "quantities": list(order.lines)}
            for order in visible
        ],
        "next_after_id": visible[-1].order_id if len(orders) > workload.limit else None,
    }
