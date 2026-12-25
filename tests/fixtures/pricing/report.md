Orders of exactly 10 items don't get the bulk discount

The docs say orders of 10 items or more get 10% off. With 11 items I get the discount, with exactly 10 I pay the full price.

    >>> from pricing import bulk_price
    >>> bulk_price(5.00, 10)
    50.0

I expected 45.0. It worked before the last release.
