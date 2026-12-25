import pytest

from inventory import Item, Stock


def make_stock():
    stock = Stock()
    stock.add(Item("A1", "Widget", 3, 2.50))
    stock.add(Item("B2", "Gadget", 12, 1.25))
    return stock


def test_add_merges_same_sku():
    stock = make_stock()
    stock.add(Item("A1", "Widget", 4, 2.50))
    assert stock.total_value() == 32.50


def test_remove_rejects_overdraw():
    stock = make_stock()
    with pytest.raises(ValueError):
        stock.remove("A1", 10)


def test_total_value():
    assert make_stock().total_value() == 22.50


def test_low_stock():
    stock = make_stock()
    stock.remove("B2", 8)
    assert stock.low_stock() == ["A1", "B2"]
