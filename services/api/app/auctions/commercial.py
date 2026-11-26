"""Published full-basket rules and supplier-authored, exactly reconciling prices."""
from decimal import Decimal as D, ROUND_HALF_UP
from app.core.security import fail
from app.sales import common as c

POLICY='delivered_net_full_basket_v1'


def supported(item):
    return item.config.get('evaluation_policy')==POLICY and bool(item.config.get('award_rules'))


def money(value):return D(value).quantize(D('.01'),rounding=ROUND_HALF_UP)


def breakdown(item,data):
    if not supported(item):
        if data.breakdown:fail(422,'auction_unpublished_breakdown','This publication does not define item-level commercial breakdown rules.')
        return {}
    if sorted(b.lot for b in data.breakdown)!=list(range(len(item.config['lots']))):
        fail(422,'auction_breakdown_coverage','Provide one complete commercial breakdown for every lot.')
    prices={p.lot:D(p.amount) for p in data.prices};source={line['id']:line for line in item.config['lines']}
    lots=[];net=tax=freight=other=charges_tax=D(0)
    for b in sorted(data.breakdown,key=lambda x:x.lot):
        lot=item.config['lots'][b.lot]
        if len(b.items)!=len(lot['source_line_ids']) or {str(line.source_line_id) for line in b.items}!=set(lot['source_line_ids']):
            fail(422,'auction_item_coverage','Quote every source item in its published lot exactly once.')
        lines=[]
        for entry in b.items:
            src=source[str(entry.source_line_id)];quantity=D(src['quantity'])
            if quantity*entry.unit_price>D('999999999999'):fail(422,'auction_amount_limit','The item exceeds the supported standard procurement amount limit.')
            amount=money(quantity*entry.unit_price);gst=money(amount*D(src['tax_rate'])/100)
            lines.append({**src,'unit_price':format(entry.unit_price,'f'),'net_amount':str(amount),'tax_amount':str(gst)})
        subtotal=sum((D(line['net_amount']) for line in lines),D(0))
        if subtotal+b.freight+b.other_charges!=prices[b.lot]:fail(422,'auction_lot_reconciliation','Item net values plus included freight and other charges must exactly match the submitted net lot total.')
        gst=sum((D(line['tax_amount']) for line in lines),D(0));charge_gst=money((freight+other+b.freight+b.other_charges)*D(item.config['award_rules']['charges_tax_rate'])/100)-charges_tax
        lots.append({'lot':b.lot,'name':lot['name'],'lines':lines,'net_amount':str(subtotal),'freight':str(b.freight),'other_charges':str(b.other_charges),
            'tax_amount':str(gst),'charges_tax':str(charge_gst),'delivered_net':str(prices[b.lot]),'gross_total':str(prices[b.lot]+gst+charge_gst)})
        net+=subtotal;tax+=gst;freight+=b.freight;other+=b.other_charges;charges_tax+=charge_gst
    # PO invoices calculate charges GST once per document. Do the same here.
    charges_tax=money((freight+other)*D(item.config['award_rules']['charges_tax_rate'])/100)
    if net+freight+other+tax+charges_tax>D('999999999999'):fail(422,'auction_amount_limit','The gross basket exceeds the supported standard procurement amount limit.')
    return c.encode({'policy':POLICY,'lots':lots,'net_amount':net,'tax_amount':tax,'freight':freight,'other_charges':other,'charges_tax':charges_tax,
        'charges_tax_rate':item.config['award_rules']['charges_tax_rate'],'delivered_net':net+freight+other,'gross_total':net+freight+other+tax+charges_tax,
        'delivery_on':item.config['required_on'],'payment_term_id':item.config['payment_term_id'],'payment_term_days':item.config['payment_term_days']})
