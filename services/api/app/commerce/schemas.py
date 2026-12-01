from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, model_validator
from app.masters.schemas import Input
from app.sales.schemas import SalesCommand, VersionCommand

class FulfilmentSchedule(VersionCommand):
    expected_dispatch_date: date | None = Field(description='An estimate, not a guaranteed delivery date. Blank clears the estimate.')

class StoreFulfilment(Input):
    out_of_stock: Literal['hide','show_unavailable','allow_backorder'] = 'show_unavailable'
    warehouse_ids: list[UUID] = Field(default_factory=list,max_length=100,json_schema_extra={'reference':'warehouses','multiple':True})
    disclose_quantity: bool = False
    fulfilment_policy: Literal['wait_complete'] = 'wait_complete'
    @model_validator(mode='after')
    def unique_sites(self):
        if len(set(self.warehouse_ids))!=len(self.warehouse_ids):raise ValueError('Select each fulfilment warehouse once.')
        return self

# ---- Configurable storefront: every field has a safe default so older stores keep working unchanged. ----
Text200 = Annotated[str,Field(default='',max_length=200)]
class StoreBranding(Input):
    accent: Literal['teal','navy','green','burgundy','amber','violet','slate'] = 'teal'
    mark: str = Field(default='',max_length=2,description='One or two letters for the logo mark; blank uses the first letter of the store title.')
    tagline: str = Field(default='Supplies for hotels, restaurants & cafés',max_length=120)
    footer_text: str = Field(default='Your catalogue, agreed prices and business orders in one place.',max_length=300)
class StoreAnnouncement(Input):
    enabled: bool = False
    text: str = Field(default='',max_length=200)
    tone: Literal['info','success','warning'] = 'info'
    link_label: str = Field(default='',max_length=40)
    link_url: str = Field(default='',max_length=300,pattern=r'^(|/[^\s]*|https://[^\s]+)$')
class StoreUsp(Input):
    title: str = Field(min_length=1,max_length=60)
    text: str = Field(default='',max_length=100)
class StoreHome(Input):
    show_hero: bool = True
    hero_kicker: str = Field(default='Business supplies · one connected account',max_length=80)
    hero_note: str = Field(default='Browse products. Sign in for your agreed prices and business ordering.',max_length=200)
    cta_label: str = Field(default='Browse catalogue',max_length=40)
    show_promos: bool = True
    show_categories: bool = True
    featured_category_ids: list[UUID] = Field(default_factory=list,max_length=40)
    show_usps: bool = True
    usps: list[StoreUsp] = Field(default_factory=lambda:[StoreUsp(title='Agreed business pricing',text='Your contract prices at checkout'),StoreUsp(title='Delivery or pickup',text='Choose what suits your kitchen'),
        StoreUsp(title='Account payment terms',text='Order on your agreed terms'),StoreUsp(title='Dedicated account team',text='Help with stock and scheduling')],max_length=4)
class StoreCatalogue(Input):
    page_size: Literal[12,24,36,48] = 24
    sort: Literal['name','code','newest'] = 'name'
    show_sku: bool = True
    show_availability: bool = True
    guest_price_text: str = Field(default='Sign in for your agreed price',max_length=80)
class StoreCheckout(Input):
    delivery_methods: list[Literal['delivery','pickup']] = Field(default_factory=lambda:['delivery','pickup'],min_length=1,max_length=2)
    require_reference: bool = True
    reference_label: str = Field(default='PO / reference',min_length=1,max_length=40)
    allow_notes: bool = True
    min_lead_days: int = Field(default=0,ge=0,le=60)
    checkout_note: str = Field(default='',max_length=500)
    @model_validator(mode='after')
    def unique_methods(self):
        if len(set(self.delivery_methods))!=len(self.delivery_methods):raise ValueError('Choose each delivery method once.')
        return self
class StoreFeatures(Input):
    packaging_enquiries: bool = True
    customer_auctions: bool = True
    reorder: bool = True
    support_link: bool = True
    supplier_auctions_link: bool = True  # shown as the “Supplier portal” link
    reviews: bool = True
    wishlist: bool = True
class StoreContact(Input):
    email: str = Field(default='',max_length=200,pattern=r'^(|[^@\s]+@[^@\s]+\.[^@\s]+)$')
    phone: str = Field(default='',max_length=40)
    whatsapp: str = Field(default='',max_length=40,pattern=r'^(|\+?[0-9 ]{6,20})$')
    address: str = Field(default='',max_length=300)
    hours: str = Field(default='',max_length=120)
class StorePolicies(Input):
    terms: str = Field(default='',max_length=20000)
    returns: str = Field(default='',max_length=20000)
    privacy: str = Field(default='',max_length=20000)
class StoreSeo(Input):
    meta_title: str = Field(default='',max_length=70)
    meta_description: str = Field(default='',max_length=160)
class StoreOpening(Input):
    title: str = Field(min_length=1,max_length=120)
    department: str = Field(default='',max_length=80)
    location: str = Field(default='',max_length=120)
    employment_type: Literal['full_time','part_time','contract','internship'] = 'full_time'
    experience: str = Field(default='',max_length=80)
    description: str = Field(default='',max_length=4000)
    posted_on: date | None = None
    is_open: bool = True
class StoreFaq(Input):
    question: str = Field(min_length=1,max_length=200)
    answer: str = Field(min_length=1,max_length=4000)
class StorePages(Input):
    about_heading: str = Field(default='',max_length=120)
    about: str = Field(default='',max_length=20000)
    show_careers: bool = True
    careers_intro: str = Field(default='',max_length=4000)
    careers_email: str = Field(default='',max_length=200,pattern=r'^(|[^@\s]+@[^@\s]+\.[^@\s]+)$')
    openings: list[StoreOpening] = Field(default_factory=list,max_length=50)
    care_intro: str = Field(default='',max_length=2000)
    faqs: list[StoreFaq] = Field(default_factory=list,max_length=30)
HTTPS = r'^(|https://[^\s]{4,})$'
class StoreFooter(Input):
    help_band: bool = True
    help_heading: str = Field(default="We're always here to help",max_length=80)
    payment_methods: list[Literal['upi','visa','mastercard','rupay','amex','netbanking','neft_rtgs','cheque','cash','credit_account']] = Field(default_factory=lambda: ['credit_account','neft_rtgs','upi'],max_length=10)
    app_ios_url: str = Field(default='',max_length=300,pattern=HTTPS)
    app_android_url: str = Field(default='',max_length=300,pattern=HTTPS)
    facebook: str = Field(default='',max_length=300,pattern=HTTPS)
    x: str = Field(default='',max_length=300,pattern=HTTPS)
    instagram: str = Field(default='',max_length=300,pattern=HTTPS)
    linkedin: str = Field(default='',max_length=300,pattern=HTTPS)
    youtube: str = Field(default='',max_length=300,pattern=HTTPS)
class StoreConfig(Input):
    branding: StoreBranding = Field(default_factory=StoreBranding)
    announcement: StoreAnnouncement = Field(default_factory=StoreAnnouncement)
    home: StoreHome = Field(default_factory=StoreHome)
    catalogue: StoreCatalogue = Field(default_factory=StoreCatalogue)
    checkout: StoreCheckout = Field(default_factory=StoreCheckout)
    features: StoreFeatures = Field(default_factory=StoreFeatures)
    contact: StoreContact = Field(default_factory=StoreContact)
    policies: StorePolicies = Field(default_factory=StorePolicies)
    seo: StoreSeo = Field(default_factory=StoreSeo)
    pages: StorePages = Field(default_factory=StorePages)
    footer: StoreFooter = Field(default_factory=StoreFooter)

def store_config(raw) -> dict:
    """Saved configuration merged over defaults; unknown or invalid old values fall back to defaults per section."""
    out = {}
    for name,field in StoreConfig.model_fields.items():
        try: out[name] = field.annotation.model_validate((raw or {}).get(name) or {}).model_dump(mode='json')
        except ValueError: out[name] = field.annotation().model_dump(mode='json')
    return out

class StoreInput(SalesCommand):
    config: StoreConfig = Field(default_factory=StoreConfig)
    fulfilment: StoreFulfilment = Field(default_factory=StoreFulfilment)
    slug: str = Field(min_length=3,max_length=60,pattern=r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
    title: str = Field(min_length=1,max_length=200)
    introduction: str = Field(default='',max_length=2000)
    is_enabled: bool = False
    version: int | None = Field(default=None,ge=1)
class AccessInput(SalesCommand):
    user_id: UUID
    customer_id: UUID
    is_active: bool = True
    version: int | None = Field(default=None,ge=1)
class MediaInput(SalesCommand):
    attachment_id: UUID
    is_published: bool = True
    sort_order: int = Field(default=0,ge=0,le=1000)
    version: int | None = Field(default=None,ge=1)
class BundleTag(Input):
    id: UUID
    ref: str = Field(pattern=r'^[a-z0-9]{6,40}$',description='Distinguishes two configurations of the same bundle in one cart.')
    name: str = Field(min_length=1,max_length=200)
class CartLine(Input):
    product_id: UUID
    quantity: Annotated[Decimal,Field(gt=0,le=999999999,decimal_places=4)]
    uom_id: UUID | None = None
    bundle: BundleTag | None = Field(default=None,description='Set when the line is a component of a bundle; pricing and orders use the combined product quantities.')
class CartInput(SalesCommand):
    version: int | None = Field(default=None,ge=1)
    lines: list[CartLine] = Field(default_factory=list,max_length=100)
class CheckoutInput(VersionCommand):
    accept_backorder: bool = False
    quote_token: str = Field(min_length=64,max_length=64)
    delivery_method: Literal['delivery','pickup'] = 'delivery'
    delivery_address_id: UUID | None = None
    delivery_date: date | None = None
    customer_reference: str = Field(default='',max_length=120)
    notes: str = Field(default='',max_length=5000)
class EnquiryInput(SalesCommand):
    product_id: UUID | None = None
    title: str = Field(min_length=1,max_length=200)
    branding_requirements: str = Field(min_length=1,max_length=5000)
    quantity: Annotated[Decimal,Field(gt=0,le=999999999,decimal_places=4)]
    unit: str = Field(min_length=1,max_length=40)
    needed_by: date | None = None
class EnquiryDecision(VersionCommand):
    status: Literal['in_review','quoted','closed']
    quotation_id: UUID | None = None
    response: str = Field(min_length=1,max_length=2000)
