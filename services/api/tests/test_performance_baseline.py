"""Bounded local ASGI/PostgreSQL latency regression; not a production load test."""
import json
import math
import platform
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

from app.masters import models as master
from test_sales import sales, create


def test_catalogue_and_operational_read_latency(client, sales, db):
    # Representative master counts, scoped to a rolled-back test company.
    for i in range(199):
        db.add(master.Product(company_id=sales['company'], code=f'PERF-{i:03}',
            name=f'Paper container {i + 1} ml', uom_id=sales['uom'].id,
            purchase_uom_id=sales['uom'].id, sales_uom_id=sales['uom'].id,
            standard_cost=60, standard_selling_price=100, gst_rate=18))
    for i in range(99):
        db.add(master.Customer(company_id=sales['company'], code=f'PERF-C-{i:03}',
            name=f'Benchmark restaurant {i + 1}', legal_name=f'Benchmark restaurant {i + 1}',
            sales_executive_id=sales['accounts']['field'].id, credit_limit=10000))
    db.commit()
    for _ in range(25):
        create(client, sales)
    paths = ['/api/v1/masters/products', '/api/v1/masters/customers',
             '/api/v1/sales/orders', '/api/v1/wms/balances', '/api/v1/reports/run/sales-orders']
    measurements = []
    for path in paths:
        assert client.get(path, headers=sales['owner']).status_code == 200
        timings = []
        for _ in range(20):
            started = perf_counter()
            response = client.get(path, headers=sales['owner'])
            timings.append(round((perf_counter() - started) * 1000, 2))
            assert response.status_code == 200
        ordered = sorted(timings)
        measurements.append({'endpoint': path, 'requests': len(timings),
            'p50_ms': ordered[math.ceil(len(ordered) * .50) - 1],
            'p95_ms': ordered[math.ceil(len(ordered) * .95) - 1], 'max_ms': max(timings)})
    result = {'checked_at': datetime.now(timezone.utc).isoformat(),
        'kind': 'local serial ASGI/PostgreSQL baseline', 'python': platform.python_version(),
        'products': 200, 'customers': 100, 'draft_orders_and_report_lines': 25, 'warmup_per_endpoint': 1,
        'concurrent_clients': 1, 'threshold_p95_ms': 2000, 'threshold_max_ms': 5000,
        'production_capacity_certified': False, 'measurements': measurements}
    target = Path(__file__).resolve().parents[3] / 'artifacts' / 'step21-performance.json'
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(result, indent=2), encoding='utf-8')
    assert all(m['p95_ms'] < 2000 and m['max_ms'] < 5000 for m in measurements), result
