from dataclasses import dataclass
from . import models as m, schemas as s


@dataclass(frozen=True)
class PricingResource:
    key: str
    title: str
    model: type
    schema: type[s.DatedInput]


RESOURCES = [
    PricingResource('price-items', 'Price list items', m.PriceListItem, s.PriceItemInput),
    PricingResource('customer-prices', 'Customer product prices', m.CustomerPrice, s.CustomerPriceInput),
    PricingResource('category-discounts', 'Customer category discounts', m.CategoryDiscount, s.CategoryDiscountInput),
    PricingResource('quantity-slabs', 'Quantity slabs', m.QuantitySlab, s.SlabInput),
    PricingResource('promotions', 'Promotions', m.Promotion, s.PromotionInput),
]
BY_KEY = {r.key: r for r in RESOURCES}
