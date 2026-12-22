from app.api.schemas import UserInfo
from app.db.models import User

MODULES = [
    {'id': 'reports', 'name': 'Reports & Analytics', 'description': 'Shared business reports, analysis and Excel/CSV exports.', 'permission': 'reports.view'},
    {'id': 'masters', 'name': 'Master Data', 'description': 'Products, customers, suppliers and warehouse configuration.', 'permission': 'masters.view'},
    {'id': 'crm', 'name': 'Sales CRM', 'description': 'Territories, visits, attendance and sales opportunities.', 'permission': 'crm.view'},
    {'id': 'sales', 'name': 'Sales Orders', 'description': 'Quotations, pricing, credit checks and order fulfilment.', 'permission': 'sales.view'},
    {'id': 'commerce', 'name': 'Customer Commerce', 'description': 'Catalogue, customer accounts and repeat ordering.', 'permission': 'commerce.view'},
    {'id': 'wms', 'name': 'Warehouse', 'description': 'Receiving, stock reservation, picking and packing.', 'permission': 'wms.view'},
    {'id': 'srm', 'name': 'Procurement', 'description': 'Supplier onboarding, RFQs and purchase orders.', 'permission': 'srm.view'},
    {'id': 'logistics', 'name': 'Logistics', 'description': 'Delivery runs, proof of delivery and dispatch.', 'permission': 'logistics.view'},
    {'id': 'finance', 'name': 'Finance', 'description': 'Receivables, payables, credit and collections.', 'permission': 'finance.view'},
    {'id': 'service', 'name': 'Customer Service', 'description': 'Complaints, returns, replacements and resolution.', 'permission': 'service.view'},
    {'id': 'approvals', 'name': 'Approvals', 'description': 'A shared approval inbox across the business.', 'permission': 'approvals.view'},
    {'id': 'documents', 'name': 'Documents', 'description': 'Controlled business attachments, versions and expiry.', 'permission': 'documents.view'},
    {'id': 'work', 'name': 'Tasks & Exceptions', 'description': 'Assigned work, notifications and proactive operational exceptions.', 'permission': 'work.view'},
    {'id': 'owner', 'name': 'Control Tower', 'description': 'Business performance and management exceptions.', 'permission': 'owner.view'},
]

PERMISSIONS = {
    'platform.dashboard.view': 'View workspace dashboard',
    'platform.users.view': 'View company users',
    'platform.roles.view': 'View role permission definitions',
    'platform.audit.view': 'View company audit events',
    'platform.sync.write': 'Synchronize personal foundation notes',
    **{module['permission']: f"Access {module['name']}" for module in MODULES},
}
BASE = {'platform.dashboard.view'}
ROLE_DEFINITIONS = {
    'owner': ('Owner', set(PERMISSIONS)),
    'system_admin': ('System Administrator', BASE | {'platform.users.view', 'platform.roles.view', 'platform.audit.view', 'masters.view'}),
    'sales_executive': ('Sales Executive', BASE | {'crm.view', 'sales.view', 'platform.sync.write'}),
    'sales_manager': ('Sales Manager', BASE | {'crm.view', 'sales.view', 'approvals.view', 'platform.sync.write'}),
    'buyer': ('Buyer', BASE | {'srm.view'}),
    'procurement_manager': ('Procurement Manager', BASE | {'srm.view', 'approvals.view'}),
    'warehouse': ('Warehouse', BASE | {'wms.view', 'platform.sync.write'}),
    'operations': ('Operations', BASE | {'wms.view', 'sales.view', 'logistics.view'}),
    'logistics_manager': ('Logistics Manager', BASE | {'logistics.view', 'approvals.view', 'platform.sync.write'}),
    'driver': ('Driver', BASE | {'logistics.view', 'platform.sync.write'}),
    'finance': ('Finance', BASE | {'finance.view', 'approvals.view'}),
    'customer_service': ('Customer Service', BASE | {'service.view', 'sales.view'}),
    'catalog_admin': ('Catalog / Pricing Admin', BASE | {'masters.view', 'commerce.view'}),
    'customer': ('Customer', BASE | {'commerce.view'}),
    'supplier': ('Supplier', BASE | {'srm.view'}),
    'auditor': ('Auditor', {code for code in PERMISSIONS if code.endswith('.view')}),
}


for group in ('products', 'customers', 'suppliers', 'warehouses', 'supporting', 'logistics'):
    for action in ('view', 'manage'):
        PERMISSIONS[f'masters.{group}.{action}'] = f'{action.title()} {group} master data'
for code in ('platform.users.manage', 'platform.roles.manage', 'platform.settings.view', 'platform.settings.manage',
             'platform.sequences.view', 'platform.sequences.manage', 'platform.owner.manage',
             'masters.supplier_bank.view', 'masters.supplier_bank.manage'):
    PERMISSIONS[code] = code.replace('.', ' ').replace('_', ' ').capitalize()

def extend(role, grants):
    name, existing = ROLE_DEFINITIONS[role]
    ROLE_DEFINITIONS[role] = (name, existing | set(grants))

extend('owner', PERMISSIONS)
extend('system_admin', set(PERMISSIONS) - {'platform.owner.manage', 'owner.view'})
extend('auditor', {p for p in PERMISSIONS if p.endswith('.view')} - {'masters.supplier_bank.view'})
for role, groups, edit in [
    ('sales_executive', ['products', 'customers', 'supporting'], ['customers']),
    ('sales_manager', ['products', 'customers', 'supporting'], ['customers']),
    ('buyer', ['products', 'suppliers', 'supporting'], ['suppliers']),
    ('procurement_manager', ['products', 'suppliers', 'supporting'], ['suppliers']),
    ('warehouse', ['products', 'warehouses', 'supporting'], []),
    ('operations', ['products', 'customers', 'warehouses', 'logistics', 'supporting'], ['warehouses', 'logistics']),
    ('logistics_manager', ['customers', 'warehouses', 'logistics', 'supporting'], ['logistics']),
    ('finance', ['products', 'customers', 'suppliers', 'supporting'], ['supporting']),
    ('customer_service', ['products', 'customers', 'supporting'], []),
    ('catalog_admin', ['products', 'supporting'], ['products', 'supporting']),
]:
    extend(role, {'masters.view'} | {f'masters.{g}.view' for g in groups} | {f'masters.{g}.manage' for g in edit})
for role in ('finance', 'procurement_manager'):
    extend(role, {'masters.supplier_bank.view', 'masters.supplier_bank.manage'})
extend('finance', {'platform.settings.view', 'platform.sequences.view'})

PERMISSIONS.update({'pricing.view': 'View commercial pricing and calculate estimates',
                    'pricing.manage': 'Manage price lists, contracts, slabs, promotions and commercial rules',
                    'pricing.simulate': 'Simulate dates and override assigned price lists'})
for role in ('owner', 'system_admin', 'catalog_admin'):
    extend(role, {'pricing.view', 'pricing.manage', 'pricing.simulate'})
for role in ('sales_executive', 'sales_manager', 'operations', 'finance', 'customer_service', 'auditor'):
    extend(role, {'pricing.view'})
extend('sales_manager', {'pricing.simulate'})

PERMISSIONS['masters.products.approve'] = 'Approve products for the catalogue and storefront'
for role in ('owner', 'system_admin', 'catalog_admin'):
    extend(role, {'masters.products.approve'})


def permission_codes(user: User) -> set[str]:
    return {permission.code for role in user.roles if role.company_id is None or role.company_id == user.company_id
            for permission in role.permissions}


def user_info(user: User) -> UserInfo:
    return UserInfo(id=user.id, email=user.email, full_name=user.full_name,
                    company_id=user.company_id, company_name=user.company.name,
                    roles=sorted(role.code for role in user.roles), permissions=sorted(permission_codes(user)))

# CRM permissions distinguish personal field workflows, management and read-only oversight.
CRM_PERMISSIONS = {
    'crm.write': 'Manage assigned CRM prospects and field activities',
    'crm.manage': 'Allocate territories, reassign prospects, manage targets and visit policy',
    'crm.all.view': 'View CRM activity across the company',
    'crm.expenses.approve': 'Approve or reject other executives sales expenses',
}
PERMISSIONS.update(CRM_PERMISSIONS)
for role in ('owner', 'system_admin', 'sales_manager'):
    extend(role, {'crm.view', *CRM_PERMISSIONS})
extend('sales_executive', {'crm.write'})
extend('auditor', {'crm.all.view'})

# Step 5 commercial workflow permissions. Customer portal ordering is bound in Step 6.
SALES_PERMISSIONS = {
    'sales.write': 'Create and revise assigned quotations and draft orders',
    'sales.manage': 'Manage company sales documents and confirmed-order cancellation',
    'sales.all.view': 'View company-wide sales documents',
    'sales.approve': 'Review another executive commercial exception',
    'sales.confirm': 'Confirm demand orders and release clear credit checks',
    'sales.credit.view': 'View scoped verified credit positions',
    'sales.credit.manage': 'Verify finance credit positions and customer credit limits',
    'sales.credit.approve': 'Approve another executive exact credit exception',
    'sales.fulfilment': 'Record evidenced warehouse stages for sales orders',
    'sales.dispatch': 'Record evidenced dispatch of packed orders',
    'sales.deliver': 'Record evidenced delivery of dispatched orders',
    'sales.close': 'Close delivered and financially reconciled orders',
    'sales.demand.view': 'Read nonfinancial confirmed demand for downstream modules',
}
PERMISSIONS.update(SALES_PERMISSIONS)
for role in ('owner', 'system_admin'): extend(role, {'sales.view', *SALES_PERMISSIONS})
extend('sales_executive', {'sales.write', 'sales.confirm', 'sales.credit.view'})
extend('sales_manager', {'sales.write', 'sales.manage', 'sales.all.view', 'sales.approve', 'sales.confirm', 'sales.credit.view'})
extend('finance', {'sales.view', 'sales.all.view', 'sales.credit.view', 'sales.credit.manage', 'sales.credit.approve', 'sales.close', 'sales.demand.view'})
extend('operations', {'sales.all.view', 'sales.fulfilment', 'sales.dispatch', 'sales.deliver', 'sales.close', 'sales.demand.view'})
extend('warehouse', {'sales.demand.view'})
extend('logistics_manager', {'sales.demand.view'})
extend('auditor', {'sales.all.view', 'sales.credit.view', 'sales.demand.view'})

COMMERCE_PERMISSIONS = {
    'commerce.manage': 'Configure storefront and explicitly publish product images',
    'commerce.accounts.manage': 'Link existing customer users to canonical business accounts',
    'commerce.customer': 'Shop and view the linked business customer account',
    'commerce.enquiries.manage': 'Review company packaging enquiries and link approved quotations',
}
PERMISSIONS.update(COMMERCE_PERMISSIONS)
for role in ('owner','system_admin'): extend(role, {'commerce.view', *COMMERCE_PERMISSIONS.keys()} - {'commerce.customer'})
extend('catalog_admin', {'commerce.manage'})
extend('sales_manager', {'commerce.view','commerce.enquiries.manage'})
extend('customer', {'commerce.customer'})

WMS_PERMISSIONS = {
    'wms.receive':'Receive supplier goods against an external PO reference',
    'wms.qc':'Inspect goods and segregate or resolve held stock',
    'wms.move':'Put away accepted goods and transfer between bins',
    'wms.transfer':'Dispatch and receive warehouse transfers',
    'wms.reserve':'Reserve/release sales demand and refresh procurement requirements',
    'wms.pick':'Pick reserved stock and return picked goods to bins',
    'wms.pack':'Record cartons, weight and completed packing',
    'wms.dispatch':'Post packed sales order dispatch to the stock ledger',
    'wms.count':'Perform cycle counts',
    'wms.adjust':'Request evidenced stock adjustments and opening stock',
    'wms.adjust.approve':'Approve or reject another operator stock variance',
}
PERMISSIONS.update(WMS_PERMISSIONS)
for role in ('owner','system_admin','operations'): extend(role, {'wms.view',*WMS_PERMISSIONS})
extend('warehouse', set(WMS_PERMISSIONS)-{'wms.adjust.approve','wms.dispatch'})
extend('logistics_manager', {'wms.view','wms.dispatch','wms.transfer'})
extend('auditor', {'wms.view'})

PROCUREMENT_PERMISSIONS = {
    'srm.internal':'View company procurement documents and commercial comparison',
    'srm.write':'Create requirements, sourcing documents, Purchase Orders and inbound advice',
    'srm.approve':'Review another buyer requisition, award or Purchase Order',
    'srm.accounts.manage':'Link Supplier-role logins to canonical supplier accounts',
    'srm.portal':'Access only the linked supplier inbox, offers, orders, invoices and payments',
    'srm.invoice.write':'Register and correct unapproved supplier invoices',
    'srm.invoice.match':'Perform three-way match against approved PO and QC-accepted GRNs',
    'srm.invoice.approve':'Approve another maker matched supplier invoice',
    'srm.payment.write':'Record evidenced supplier settlement for review',
    'srm.payment.approve':'Approve another maker supplier settlement record',
}
PERMISSIONS.update(PROCUREMENT_PERMISSIONS)
for role in ('owner','system_admin'):extend(role,{'srm.view',*PROCUREMENT_PERMISSIONS}-{'srm.portal'})
extend('buyer',{'srm.internal','srm.write'})
extend('procurement_manager',{'srm.internal','srm.write','srm.approve'})
extend('finance',{'srm.view','srm.internal','srm.invoice.write','srm.invoice.match','srm.invoice.approve','srm.payment.write','srm.payment.approve'})
extend('auditor',{'srm.view','srm.internal'})
extend('supplier',{'srm.portal'})

ONBOARDING_PERMISSIONS = {
    'onboarding.view':'View supplier applications and expiry alerts',
    'onboarding.manage':'Configure public supplier registration',
    'onboarding.verify':'Verify supplier company and compliance documents',
    'onboarding.procurement':'Review supplier capabilities and resolve canonical identity',
    'onboarding.finance':'Independently verify bank evidence and validate supplier finance details',
    'onboarding.approve':'Approve reviewed applications or explicitly approve trusted Supplier Master accounts',
    'onboarding.activate':'Activate approved suppliers and complete revalidation',
}
PERMISSIONS.update(ONBOARDING_PERMISSIONS)
for role in ('owner','system_admin'):extend(role,set(ONBOARDING_PERMISSIONS))
extend('buyer',{'onboarding.view','onboarding.verify'})
extend('procurement_manager',{'onboarding.view','onboarding.verify','onboarding.procurement'})
extend('finance',{'onboarding.view','onboarding.finance'})
extend('auditor',{'onboarding.view'})

LOGISTICS_PERMISSIONS = {
    'logistics.all.view':'View company delivery plans, POD, COD, freight and KPIs',
    'logistics.manage':'Plan deliveries and runs, sequence stops and assign drivers/vehicles',
    'logistics.drive':'Execute assigned routes, GPS check-ins and proof of delivery',
    'logistics.return':'Receive undelivered goods into warehouse hold stock',
    'logistics.freight':'Register transporter freight invoices against completed runs',
    'logistics.finance':'Independently verify collected COD and transporter freight bills',
}
PERMISSIONS.update(LOGISTICS_PERMISSIONS)
for role in ('owner','system_admin'):extend(role,{'logistics.view',*LOGISTICS_PERMISSIONS})
extend('logistics_manager',{'logistics.view','logistics.all.view','logistics.manage','logistics.drive','logistics.freight'})
extend('operations',{'logistics.view','logistics.all.view','logistics.manage','logistics.drive','logistics.return','logistics.freight'})
extend('warehouse',{'logistics.view','logistics.all.view','logistics.return'})
extend('driver',{'logistics.drive'})
extend('finance',{'logistics.view','logistics.all.view','logistics.freight','logistics.finance'})
extend('auditor',{'logistics.view','logistics.all.view'})

FINANCE_PERMISSIONS = {'finance.manage':'Record finance receipts, notes, payments and allocations','finance.approve':'Independently approve finance transactions','finance.setup':'Activate Finance and configure cash/bank opening balances','finance.reconcile':'Import and match bank statements','finance.tax':'Verify invoice tax classification and input tax eligibility'}
PERMISSIONS.update(FINANCE_PERMISSIONS)
for role in ('owner','system_admin','finance'):extend(role, {'finance.view',*FINANCE_PERMISSIONS})

MIGRATION_PERMISSIONS={'migration.view':'View migration batches and reconciliation reports','migration.manage':'Prepare migration projects and import permitted resources','migration.approve':'Independently approve reconciled opening cutover'}
PERMISSIONS.update(MIGRATION_PERMISSIONS)
for role in ('owner','system_admin'):extend(role,MIGRATION_PERMISSIONS)
extend('finance',MIGRATION_PERMISSIONS)
extend('auditor',{'migration.view'})

SERVICE_PERMISSIONS={'service.write':'Capture and manage customer complaints and return requests',
    'service.disposition.approve':'Authorize evidenced scrap and supplier-return dispatch after inspection',
    'service.approve':'Independently authorize returns and commercial resolutions',
    'service.warehouse':'Receive, inspect and restock customer returns',
    'service.policy':'Configure complaint SLAs and retry failed notifications'}
PERMISSIONS.update(SERVICE_PERMISSIONS)
for role in ('owner','system_admin'):extend(role,{'service.view',*SERVICE_PERMISSIONS})
extend('customer_service',{'service.write'})
extend('sales_manager',{'service.view','service.write','service.approve'})
extend('operations',{'service.view','service.warehouse','service.disposition.approve'})
extend('warehouse',{'service.view','service.warehouse'})
extend('finance',{'service.view','service.approve'})

# Step 13: route administration is separate from business approval authority.
PERMISSIONS.update({'approvals.manage':'Configure company approval matrices'})
for role in ('owner','system_admin'):extend(role,{'approvals.view','approvals.manage'})
for role in ('operations','customer_service','warehouse','buyer','sales_executive','catalog_admin'):extend(role,{'approvals.view'})

PERMISSIONS.update({'work.write':'Create and progress assigned tasks', 'work.view':'View personal tasks and notifications', 'work.manage':'Assign and manage company work within existing business permissions', 'work.configure':'Configure exception routing and email retries'})
for role in ('owner','system_admin'):extend(role,{'work.view','work.manage','work.configure'})
for role in ('sales_manager','procurement_manager','operations','logistics_manager','finance'):extend(role,{'work.view','work.manage'})
for role in ('sales_executive','buyer','warehouse','customer_service','catalog_admin','auditor'):extend(role,{'work.view'})

for role in ('owner','system_admin','sales_manager','procurement_manager','operations','logistics_manager','finance','sales_executive','buyer','warehouse','customer_service','catalog_admin'):extend(role,{'work.write'})

PERMISSIONS.update({'documents.view':'View documents within source-record access', 'documents.write':'Upload and maintain controlled documents', 'documents.manage':'Manage document categories and archive evidence', 'documents.restricted':'Access restricted documents within existing business scope', 'documents.share':'Explicitly share current standard documents with source participants'})
for role in ('owner','system_admin'):extend(role,{'documents.view','documents.write','documents.manage','documents.restricted','documents.share'})
for role in ('sales_manager','procurement_manager','finance'):extend(role,{'documents.view','documents.write','documents.restricted','documents.share'})
for role in ('sales_executive','buyer','warehouse','operations','logistics_manager','customer_service','catalog_admin'):extend(role,{'documents.view','documents.write'})
for role in ('customer','supplier','driver','auditor'):extend(role,{'documents.view'})

# Step 17: reporting grants supplement existing source-module permissions.
REPORT_PERMISSIONS={'reports.view':'Access the common reporting workspace',**{f'reports.{module}.view':f'Run and export {module} reports within source scope' for module in ('sales','crm','inventory','procurement','logistics','finance','service')}}
PERMISSIONS.update(REPORT_PERMISSIONS)
for role in ('owner','auditor'):extend(role,REPORT_PERMISSIONS)
for role,modules in [('sales_executive',('sales','crm')),('sales_manager',('sales','crm','service')),('buyer',('procurement',)),('procurement_manager',('procurement',)),('warehouse',('inventory',)),('operations',('sales','inventory','logistics','service')),('logistics_manager',('logistics',)),('finance',('finance','procurement','logistics','service')),('customer_service',('service',))]:
    extend(role,{'reports.view',*(f'reports.{module}.view' for module in modules)})

# Administration alone does not grant business reporting.
_admin_name,_admin_grants=ROLE_DEFINITIONS['system_admin']
ROLE_DEFINITIONS['system_admin']=(_admin_name,_admin_grants-{'reports.view'})


PERMISSIONS.update({'events.view':'View company cross-module business handoffs','events.manage':'Retry handoffs and configure business-event automation'})
extend('owner',{'events.view','events.manage'})
extend('auditor',{'events.view'})

# Reverse auction foundation: operational authority is separate from account administration.
AUCTION_PERMISSIONS = {'auctions.view':'View internal auction configurations and history',
    'auctions.write':'Prepare and submit auction configurations',
    'auctions.approve':'Independently approve auction configurations',
    'auctions.publish':'Publish approved auction configurations',
    'auctions.manage':'Manage qualification, clarifications, auction revisions and live pause/resume/cancellation',
    'auctions.bid':'Access designated supplier auction invitations and bidder eligibility',
    'auctions.award':'Recommend closed auction awards',
    'auctions.export':'Export internal auction history, comparisons and awards',
    'auctions.award.approve':'Independently approve auction awards and create standard draft POs'}
PERMISSIONS.update(AUCTION_PERMISSIONS)
extend('owner',set(AUCTION_PERMISSIONS)-{'auctions.bid'})
extend('buyer',{'auctions.view','auctions.write','auctions.award','auctions.export'})
extend('procurement_manager',set(AUCTION_PERMISSIONS)-{'auctions.bid'})
extend('auditor',{'auctions.view','auctions.export'})
extend('supplier',{'auctions.bid'})
ROLE_DEFINITIONS['auction_manager']=('Auction Manager',BASE|{'auctions.view','auctions.write','auctions.publish','auctions.manage','auctions.award','work.view','approvals.view','documents.view','documents.write','documents.share'})
ROLE_DEFINITIONS['auction_approver']=('Auction Approver',BASE|{'auctions.view','auctions.approve','auctions.award.approve','approvals.view','work.view','documents.view'})

# ES-006–010: visibility and leadership are distinct from transaction approvals.
OPERATIONS_PERMISSIONS={'operations.view':'View authorized process progress and operational dashboards','operations.export':'Export authorized operational evidence',**{f'operations.{area}.leadership':f'View {area} leadership dashboard' for area in ('sales','supply_chain','procurement','warehouse','logistics','finance')}}
PERMISSIONS.update(OPERATIONS_PERMISSIONS)
extend('owner',OPERATIONS_PERMISSIONS)
extend('auditor',OPERATIONS_PERMISSIONS)
for role in ('sales_executive','sales_manager','buyer','procurement_manager','warehouse','operations','logistics_manager','finance','customer_service'):extend(role,{'operations.view','operations.export'})
for role,area in [('sales_manager','sales'),('procurement_manager','procurement'),('warehouse','warehouse'),('operations','warehouse'),('logistics_manager','logistics'),('finance','finance')]:extend(role,{'operations.'+area+'.leadership'})
ROLE_DEFINITIONS['supply_chain_head']=('Supply Chain Head',BASE|{'operations.view','operations.export','operations.supply_chain.leadership','operations.procurement.leadership','operations.warehouse.leadership','operations.logistics.leadership','srm.view','srm.internal','wms.view','logistics.view','logistics.all.view','masters.view','masters.products.view','masters.suppliers.view','masters.warehouses.view','masters.logistics.view','masters.supporting.view','reports.view','reports.procurement.view','reports.inventory.view','reports.logistics.view','work.view','documents.view','sales.demand.view'})

extend('supply_chain_head',{'onboarding.view'})

# RECLAIM services marketplace. Staff permissions are separate from HORECA work. Portal users (requesters and providers) hold
# reclaim.portal, which app.api.dependencies.current_user confines to the RECLAIM portal whatever other roles they are given.
RECLAIM_PERMISSIONS = {
    'reclaim.view': 'View the RECLAIM workspace',
    'reclaim.manage': 'Configure RECLAIM services, cities and commission, and decide escalations',
    'reclaim.review': 'Review RECLAIM registrations and cases',
    'reclaim.finance': 'Handle RECLAIM payments, refunds and payouts',
    'reclaim.arbitrate': 'Decide RECLAIM disputes assigned to them',
}
RECLAIM_PORTAL_PERMISSIONS = {
    'reclaim.portal': 'Use the RECLAIM portal and nothing else',
    'reclaim.requester': 'Post and manage own RECLAIM cases',
    'reclaim.provider': 'Bid on and deliver RECLAIM cases',
}
PERMISSIONS.update(RECLAIM_PERMISSIONS | RECLAIM_PORTAL_PERMISSIONS)
extend('owner', RECLAIM_PERMISSIONS)
ROLE_DEFINITIONS['reclaim_reviewer'] = ('RECLAIM Reviewer', BASE | {'reclaim.view', 'reclaim.review'})
ROLE_DEFINITIONS['reclaim_finance'] = ('RECLAIM Finance', BASE | {'reclaim.view', 'reclaim.finance'})
ROLE_DEFINITIONS['reclaim_manager'] = ('RECLAIM Manager', BASE | {'reclaim.view', 'reclaim.review', 'reclaim.manage'})
ROLE_DEFINITIONS['reclaim_arbitrator'] = ('RECLAIM Arbitrator', BASE | {'reclaim.arbitrate'})   # sees only the disputes assigned to them
ROLE_DEFINITIONS['reclaim_requester'] = ('RECLAIM Requester', {'reclaim.portal', 'reclaim.requester'})
ROLE_DEFINITIONS['reclaim_provider'] = ('RECLAIM Provider', {'reclaim.portal', 'reclaim.provider'})

# Business Intelligence (market data, places, territory planner and the AI agents) is for administrators only: the owner and
# the system administrator. Added last so no role picks it up through a sweep of '.view' permissions.
PERMISSIONS['bi.access'] = 'Use Business Intelligence: market data, places, territory planner and AI agents'
for role in ('owner', 'system_admin'):
    extend(role, {'bi.access'})
