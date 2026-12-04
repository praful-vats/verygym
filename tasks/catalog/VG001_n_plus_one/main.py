"""Candidate workspace. Repair order loading while preserving the public contract."""

import os

from fastapi import FastAPI, Query
from sqlalchemy import ForeignKey, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Line(Base):
    __tablename__ = "order_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    quantity: Mapped[int]


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer: Mapped[str]
    lines: Mapped[list[Line]] = relationship(order_by=Line.id)


app = FastAPI()
engine = create_engine(os.environ["VG_BENCHMARK_DATABASE_URL"], pool_size=2, max_overflow=0)


@app.get("/health/live")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/orders")
def orders(
    after_id: int = Query(0, ge=0), limit: int = Query(10, ge=1, le=30)
) -> dict[str, object]:
    with Session(engine) as session:
        statement = select(Order).where(Order.id > after_id).order_by(Order.id).limit(limit + 1)
        rows = list(session.scalars(statement))
        visible = rows[:limit]
        return {
            "orders": [
                {"id": order.id, "customer": order.customer, "quantities": [line.quantity for line in order.lines]}
                for order in visible
            ],
            "next_after_id": visible[-1].id if len(rows) > limit else None,
        }
