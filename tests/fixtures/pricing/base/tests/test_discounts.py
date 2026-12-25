import pytest

from pricing import BULK_THRESHOLD, apply_discount, bulk_price


def test_apply_discount_rounds_to_cents():
    assert apply_discount(19.99, 0.15) == 16.99


def test_apply_discount_rejects_bad_rate():
    with pytest.raises(ValueError):
        apply_discount(10.0, 1.5)


def test_small_order_has_no_discount():
    assert bulk_price(2.50, 3) == 7.50


def test_bulk_threshold_is_inclusive():
    assert bulk_price(5.00, BULK_THRESHOLD) == 45.00


def test_large_order_gets_bulk_rate():
    assert bulk_price(5.00, 20) == 90.00
