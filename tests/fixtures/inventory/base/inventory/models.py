from dataclasses import dataclass


@dataclass
class Item:
    sku: str
    name: str
    qty: int
    unit_cost: float

    @property
    def value(self) -> float:
        return self.qty * self.unit_cost
