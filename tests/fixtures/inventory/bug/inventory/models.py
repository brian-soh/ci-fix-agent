from dataclasses import dataclass


@dataclass
class Item:
    sku: str
    name: str
    quantity: int
    unit_cost: float

    @property
    def value(self) -> float:
        return self.quantity * self.unit_cost
