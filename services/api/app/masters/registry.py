from dataclasses import dataclass
from . import models as m, schemas as s


@dataclass(frozen=True)
class Resource:
    key: str
    title: str
    group: str
    model: type
    schema: type[s.MasterInput]
    prefix: str

    @property
    def permission(self):
        return f'masters.{self.group}'


RESOURCES = [
    Resource('products', 'Products', 'products', m.Product, s.ProductInput, 'PRD'),
    Resource('product-families','Product families','products',m.ProductFamily,s.MasterInput,'FAM'),
    Resource('replenishment-policies','Warehouse replenishment policies','products',m.ReplenishmentPolicy,s.WarehouseReplenishmentInput,'REPL'),
    Resource('service-coverage-policies','Service coverage policies','products',m.ServiceCoveragePolicy,s.ServiceCoverageInput,'SCOV'),
    Resource('customers', 'Customers', 'customers', m.Customer, s.CustomerInput, 'CUS'),
    Resource('suppliers', 'Suppliers', 'suppliers', m.Supplier, s.SupplierInput, 'SUP'),
    Resource('warehouses', 'Warehouses', 'warehouses', m.Warehouse, s.WarehouseInput, 'WH'),
    Resource('zones', 'Warehouse zones', 'warehouses', m.Zone, s.ZoneInput, 'ZN'),
    Resource('racks', 'Racks', 'warehouses', m.Rack, s.RackInput, 'RK'),
    Resource('bins', 'Bins / operational areas', 'warehouses', m.Bin, s.BinInput, 'BIN'),
    Resource('uoms', 'Units of measure', 'supporting', m.Uom, s.UomInput, 'UOM'),
    Resource('tax-codes', 'Tax codes', 'supporting', m.TaxCode, s.TaxCodeInput, 'TAX'),
    Resource('payment-terms', 'Payment terms', 'supporting', m.PaymentTerm, s.PaymentTermInput, 'TERM'),
    Resource('territories', 'Territories', 'supporting', m.Territory, s.TerritoryInput, 'TER'),
    Resource('customer-types', 'Customer types', 'supporting', m.CustomerType, s.MasterInput, 'CTYPE'),
    Resource('supplier-categories', 'Supplier categories', 'supporting', m.SupplierCategory, s.MasterInput, 'SCAT'),
    Resource('product-categories', 'Product categories', 'supporting', m.ProductCategory, s.CategoryInput, 'CAT'),
    Resource('price-lists', 'Price lists', 'supporting', m.PriceList, s.PriceListInput, 'PL'),
    Resource('vehicles', 'Vehicles', 'logistics', m.Vehicle, s.VehicleInput, 'VEH'),
    Resource('drivers', 'Drivers', 'logistics', m.Driver, s.DriverInput, 'DRV'),
    Resource('transporters', 'Transporters', 'logistics', m.Transporter, s.TransporterInput, 'TRN'),
]
BY_KEY = {r.key: r for r in RESOURCES}
BY_MODEL = {r.model: r for r in RESOURCES}
