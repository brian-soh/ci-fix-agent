from .models import Item


class Stock:
    def __init__(self) -> None:
        self._items: dict[str, Item] = {}

    def add(self, item: Item) -> None:
        if item.sku in self._items:
            self._items[item.sku].qty += item.qty
        else:
            self._items[item.sku] = item

    def remove(self, sku: str, count: int) -> None:
        item = self._items[sku]
        if count > item.qty:
            raise ValueError(f"only {item.qty} of {sku} in stock")
        item.qty -= count

    def total_value(self) -> float:
        return round(sum(i.value for i in self._items.values()), 2)

    def low_stock(self, threshold: int = 5) -> list[str]:
        return sorted(i.sku for i in self._items.values() if i.qty < threshold)
