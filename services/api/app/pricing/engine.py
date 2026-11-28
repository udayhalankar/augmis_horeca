"""The sole commercial calculation service for CRM, commerce and sales.

This module returns estimates; callers must recalculate and authorize approval
when saving commercial documents. Client-supplied totals are never inputs.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP, localcontext
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select

from app.admin.models import CompanySettings
from app.core.security import fail
from app.masters.models import Customer, PriceList, Product, ProductCategory, TaxCode, Uom
from app.masters.service import company_record
from app.services.access import permission_codes
from . import models as m, schemas as s
from .configuration import lock_configuration, uom_factor

D = Decimal
HUNDRED = D(100)


def round_to(value, places=4):
    return D(value).quantize(D(1).scaleb(-places), rounding=ROUND_HALF_UP)


@dataclass
class Context:
    db: object
    user: object
    customer: Customer
    settings: CompanySettings
    policy: m.CommercialPolicy
    price_list: PriceList | None
    channel: str
    day: object
    now: datetime
    simulation: bool


def context(db, request, user):
    lock_configuration(db, user.company_id, read=True)
    customer = company_record(db, Customer, request.customer_id, user.company_id)
    if not customer.is_active or customer.status == 'blocked':
        fail(409, 'customer_unavailable', 'Pricing is unavailable for an inactive or blocked customer.')
    settings = db.get(CompanySettings, user.company_id, populate_existing=True)
    policy = db.get(m.CommercialPolicy, user.company_id, populate_existing=True)
    if not settings or not policy:
        fail(409, 'pricing_not_configured', 'Company settings and commercial rules must be initialized first.')
    now = datetime.now(timezone.utc)
    today = now.astimezone(ZoneInfo(settings.timezone)).date()
    if (request.pricing_date is not None or request.price_list_id is not None) and not ({'pricing.manage', 'pricing.simulate'} & permission_codes(user)):
        fail(403, 'simulation_not_allowed', 'You cannot override the pricing date or customer/channel price list.')
    if request.channel == 'ecommerce' and 'commerce.view' not in permission_codes(user):
        fail(403, 'permission_denied', 'E-commerce pricing requires commerce access.')
    default_list = policy.ecommerce_price_list_id if request.channel == 'ecommerce' else policy.default_price_list_id
    list_id = request.price_list_id or customer.price_list_id or default_list
    price_list = company_record(db, PriceList, list_id, user.company_id) if list_id else None
    if price_list and not price_list.is_active:
        fail(409, 'price_list_unavailable', 'The selected price list is inactive.')
    if price_list and price_list.currency != settings.currency:
        fail(422, 'currency_mismatch', 'The selected price list must use the company currency. Currency conversion is not configured.')
    return Context(db, user, customer, settings, policy, price_list, request.channel,
                   request.pricing_date or today, now, request.pricing_date is not None or request.price_list_id is not None)


def eligible(ctx, model, *conditions):
    return list(ctx.db.scalars(select(model).where(model.company_id == ctx.user.company_id, model.is_active,
        or_(model.effective_from.is_(None), model.effective_from <= ctx.day),
        or_(model.effective_to.is_(None), model.effective_to >= ctx.day), *conditions)))


def categories(ctx, product):
    ids, seen = [], set()
    current = product.subcategory_id or product.category_id
    while current:
        if current in seen:
            fail(409, 'invalid_category_hierarchy', 'Fix the product category hierarchy before pricing.')
        seen.add(current)
        category = company_record(ctx.db, ProductCategory, current, ctx.user.company_id)
        if category.is_active:
            ids.append(category.id)
        current = category.parent_id
    return ids


def unit_rule(ctx, rules, product, requested_uom):
    # Exact requested UOM, then the product sales UOM, then base/purchase UOM.
    preference = list(dict.fromkeys([requested_uom, product.sales_uom_id, product.uom_id, product.purchase_uom_id]))
    for uom_id in preference:
        uom = company_record(ctx.db, Uom, uom_id, ctx.user.company_id)
        matches = [rule for rule in rules if rule.uom_id == uom_id] if uom.is_active else []
        if len(matches) > 1:
            fail(409, 'ambiguous_pricing', 'Overlapping unit prices need to be resolved by a pricing administrator.')
        if matches:
            return matches[0]
    return None


def price_line(ctx, line, slab_base_quantity=None):
    db = ctx.db
    product = company_record(db, Product, line.product_id, ctx.user.company_id)
    if not product.is_active or not product.in_catalogue or product.catalogue_status!='approved' or not product.sales_eligible or product.item_type!='stock_goods':
        fail(409, 'product_unavailable', 'This product is inactive.')
    if ctx.channel == 'ecommerce' and not product.publish_to_ecommerce:
        fail(409, 'product_not_published', 'This product is not enabled for e-commerce.')
    uom_id = line.uom_id or product.sales_uom_id
    uom = company_record(db, Uom, uom_id, ctx.user.company_id)
    base_uom = company_record(db, Uom, product.uom_id, ctx.user.company_id)
    if not uom.is_active or not base_uom.is_active:
        fail(409, 'uom_unavailable', 'The product’s base and selected UOM must be active.')
    factor = uom_factor(product, uom_id)
    if line.quantity != line.quantity.quantize(D(1).scaleb(-uom.decimal_places)):
        fail(422, 'quantity_precision', f'{uom.code} allows {uom.decimal_places} decimal places.')
    base_quantity = line.quantity * factor
    if base_quantity != base_quantity.quantize(D(1).scaleb(-base_uom.decimal_places)):
        fail(422, 'base_quantity_precision', 'This quantity/conversion produces a fractional base unit that the base UOM does not allow.')
    category_ids = categories(ctx, product)
    price_list_id = ctx.price_list.id if ctx.price_list else None
    contract = unit_rule(ctx, eligible(ctx, m.CustomerPrice, m.CustomerPrice.customer_id == ctx.customer.id,
                         m.CustomerPrice.product_id == product.id), product, uom_id)
    list_rule = unit_rule(ctx, eligible(ctx, m.PriceListItem, m.PriceListItem.price_list_id == price_list_id,
                          m.PriceListItem.product_id == product.id), product, uom_id) if ctx.price_list else None
    chosen = contract or list_rule
    if chosen:
        price = chosen.unit_price / uom_factor(product, chosen.uom_id) * factor
        source = 'customer_product_price' if contract else 'price_list_item'
    elif ctx.price_list is None or ctx.price_list.price_type == 'standard':
        if product.standard_selling_price <= 0:
            fail(409, 'price_not_configured', 'Set a standard selling price or an effective product price.')
        price, source = product.standard_selling_price * factor, 'product_standard_price'
    else:
        fail(409, 'price_not_configured', 'No effective item price exists in this price list. Configure one before quoting.')
    original = round_to(price)
    price = original
    steps = [s.PricingStep(kind=source, label='Customer agreed price' if contract else ctx.price_list.name if list_rule else 'Product standard selling price',
        rule_id=chosen.id if chosen else product.id, version=chosen.version if chosen else product.version,
        unit_price_before=original, unit_price_after=original)]
    valid_until = ctx.day + timedelta(days=ctx.policy.quote_validity_days)

    def expiry(rule):
        nonlocal valid_until
        if rule.effective_to:
            valid_until = min(valid_until, rule.effective_to)

    if chosen:
        expiry(chosen)

    def apply(rule, kind, name, new_price, discount=None):
        nonlocal price
        # A configured fixed slab can only improve the current customer price.
        after = round_to(min(price, new_price))
        steps.append(s.PricingStep(kind=kind, label=name, rule_id=rule.id, version=rule.version,
            unit_price_before=price, unit_price_after=after, discount_percent=discount))
        price = after
        expiry(rule)

    if not contract and category_ids:
        discounts = eligible(ctx, m.CategoryDiscount, m.CategoryDiscount.customer_id == ctx.customer.id,
                             m.CategoryDiscount.category_id.in_(category_ids))
        if discounts:
            nearest = min(category_ids.index(rule.category_id) for rule in discounts)
            selected = [r for r in discounts if category_ids.index(r.category_id) == nearest]
            if len(selected) != 1:
                fail(409, 'ambiguous_pricing', 'Overlapping category discounts need to be resolved.')
            rule = selected[0]
            apply(rule, 'category_discount', 'Customer category discount', price * (1 - rule.discount_percent / HUNDRED), rule.discount_percent)
    slabs = eligible(ctx, m.QuantitySlab, m.QuantitySlab.product_id == product.id,
        or_(m.QuantitySlab.customer_id.is_(None), m.QuantitySlab.customer_id == ctx.customer.id),
        or_(m.QuantitySlab.price_list_id.is_(None), m.QuantitySlab.price_list_id == price_list_id))
    matched = []
    for rule in slabs:
        rule_uom = company_record(db, Uom, rule.uom_id, ctx.user.company_id)
        if not rule_uom.is_active:
            continue
        rule_factor = uom_factor(product, rule.uom_id)
        quantity = (slab_base_quantity if slab_base_quantity is not None else base_quantity) / rule_factor
        if quantity >= rule.min_quantity and (rule.max_quantity is None or quantity <= rule.max_quantity):
            matched.append(rule)
    if matched:
        specificity = lambda rule: (bool(rule.customer_id), bool(rule.price_list_id))
        best_scope = max(map(specificity, matched))
        selected = [r for r in matched if specificity(r) == best_scope]
        if len(selected) != 1:
            fail(409, 'ambiguous_pricing', 'Overlapping quantity slabs need to be resolved.')
        rule = selected[0]
        target = rule.unit_price / uom_factor(product, rule.uom_id) * factor if rule.adjustment_type == 'price' else price * (1 - rule.discount_percent / HUNDRED)
        apply(rule, 'quantity_slab', 'Quantity slab', target, rule.discount_percent if rule.adjustment_type == 'discount' else None)
    promos = eligible(ctx, m.Promotion, or_(m.Promotion.customer_id.is_(None), m.Promotion.customer_id == ctx.customer.id),
        or_(m.Promotion.product_id == product.id, m.Promotion.category_id.in_(category_ids)))
    if promos:
        rule = sorted(promos, key=lambda p: (-p.priority, -p.discount_percent, str(p.id)))[0]
        apply(rule, 'promotion', rule.name, price * (1 - rule.discount_percent / HUNDRED), rule.discount_percent)
    if line.salesperson_discount:
        after = round_to(price * (1 - line.salesperson_discount / HUNDRED))
        steps.append(s.PricingStep(kind='salesperson_discount', label='Requested salesperson discount',
            unit_price_before=price, unit_price_after=after, discount_percent=line.salesperson_discount))
        price = after
    places = ctx.settings.tax_rounding_places
    gross = round_to(original * line.quantity, places)
    net = round_to(price * line.quantity, places)
    discount = gross - net
    discount_ratio = (original - price) / original * HUNDRED if original else D(0)
    discount_percent = round_to(discount_ratio)
    tax_code = company_record(db, TaxCode, product.tax_code_id, ctx.user.company_id) if product.tax_code_id else None
    if tax_code and not tax_code.is_active:
        fail(409, 'tax_code_unavailable', 'The product tax code is inactive.')
    tax_rate = tax_code.gst_rate if tax_code else product.gst_rate
    tax_treatment = 'configured_product_rate'
    if not ctx.settings.gst_enabled:
        tax_rate, tax_treatment = D(0), 'company_gst_disabled'
    elif ctx.customer.tax_status == 'exempt':
        tax_rate, tax_treatment = D(0), 'customer_marked_exempt'
    tax_amount = round_to(net * tax_rate / HUNDRED, places)
    cost = round_to(product.standard_cost * base_quantity, places)
    margin = net - cost
    unit_cost = D(product.standard_cost) * factor
    margin_ratio = (price - unit_cost) / price * HUNDRED if price else None
    margin_percent = round_to(margin_ratio) if margin_ratio is not None else None
    floor = max(product.minimum_margin, ctx.policy.minimum_margin)
    reasons = []
    if (margin_ratio is not None and margin_ratio < floor) or (price == 0 and (unit_cost > 0 or floor > 0)):
        reasons.append('below_minimum_margin')
    if line.salesperson_discount > ctx.policy.maximum_salesperson_discount:
        reasons.append('salesperson_discount_limit_exceeded')
    if discount_ratio > ctx.policy.approval_threshold:
        reasons.append('discount_approval_threshold_exceeded')
    return s.PriceResult(customer_id=ctx.customer.id, product_id=product.id, product_code=product.code,
        product_name=product.name, channel=ctx.channel, quantity=line.quantity, uom_id=uom.id, uom_code=uom.code,
        base_quantity=base_quantity, currency=ctx.settings.currency, price_list_id=price_list_id,
        price_list_name=ctx.price_list.name if ctx.price_list else None, price_source=source, base_unit_price=original,
        final_unit_price=price, gross_amount=gross, discount_amount=discount, discount_percent=discount_percent,
        net_amount=net, tax_code_id=product.tax_code_id, tax_rate=tax_rate, tax_amount=tax_amount, tax_treatment=tax_treatment,
        line_total=net + tax_amount, cost_amount=cost, margin_amount=margin, margin_percent=margin_percent,
        minimum_margin=floor, approval_required=bool(reasons), approval_reasons=reasons,
        pricing_date=ctx.day, quote_valid_until=valid_until, calculated_at=ctx.now, is_simulation=ctx.simulation,
        product_version=product.version, customer_version=ctx.customer.version, policy_version=ctx.policy.version,
        price_list_version=ctx.price_list.version if ctx.price_list else None,
        company_settings_version=ctx.settings.version, tax_code_version=tax_code.version if tax_code else None, steps=steps)


def calculate(db, request: s.PricingInput, user):
    with localcontext() as precision:
        precision.prec = 60
        return price_line(context(db, request, user), request)


def calculate_basket(db, request: s.BasketInput, user):
    with localcontext() as precision:
        precision.prec = 60
        ctx = context(db, request, user)
        quantities = {}
        for line in request.lines:
            product = company_record(db, Product, line.product_id, user.company_id)
            factor = uom_factor(product, line.uom_id or product.sales_uom_id)
            quantities[line.product_id] = quantities.get(line.product_id, D(0)) + line.quantity * factor
        lines = [price_line(ctx, line, quantities[line.product_id]) for line in request.lines]
        total = lambda key: sum((getattr(line, key) for line in lines), D(0))
        net = total('net_amount')
        minimum_met = net >= ctx.policy.minimum_order
        reasons = sorted({reason for line in lines for reason in line.approval_reasons})
        blocking = [] if minimum_met else ['minimum_order_not_met']
        if ctx.simulation:
            blocking.append('simulation_requires_live_repricing')
        return s.BasketResult(customer_id=ctx.customer.id, channel=ctx.channel, currency=ctx.settings.currency, lines=lines,
            gross_amount=total('gross_amount'), discount_amount=total('discount_amount'), net_amount=net,
            tax_amount=total('tax_amount'), total_before_delivery=total('line_total'), minimum_order=ctx.policy.minimum_order,
            minimum_order_met=minimum_met, free_delivery_threshold=ctx.policy.free_delivery_threshold,
            free_delivery_eligible=net >= ctx.policy.free_delivery_threshold if ctx.policy.free_delivery_threshold is not None else None,
            approval_required=bool(reasons), approval_reasons=reasons, blocking_reasons=blocking,
            can_proceed=not reasons and not blocking, quote_valid_until=min(line.quote_valid_until for line in lines),
            is_simulation=ctx.simulation)
