# Results

## Test invoices

| | Invoices | Paid without a person | Good invoices paid | Wrong payments | Share of payments that are wrong | Amount paid wrongly (INR) |
|---|---:|---:|---:|---:|---:|---:|
| Autopilot | 300 | 209 (70%) | 209 of 217 | 0 | 0.0% | 0 |
| Autopilot, PDFs only | 204 | 147 (72%) | 147 of 148 | 0 | 0.0% | 0 |
| Autopilot, scans only | 96 | 62 (65%) | 62 of 69 | 0 | 0.0% | 0 |
| Without the confidence threshold | 300 | 209 (70%) | 209 of 217 | 0 | 0.0% | 0 |
| First reader only, no second model | 300 | 180 (60%) | 180 of 217 | 0 | 0.0% | 0 |
| The larger model decides alone | 100 | 45 (45%) | 39 of 73 | 6 | 13.3% | 969,068 |
| Autopilot on the same invoices | 100 | 69 (69%) | 69 of 73 | 0 | 0.0% | 0 |

## Suppliers with layouts never seen before

| | Invoices | Paid without a person | Good invoices paid | Wrong payments | Share of payments that are wrong | Amount paid wrongly (INR) |
|---|---:|---:|---:|---:|---:|---:|
| Autopilot | 60 | 23 (38%) | 23 of 43 | 0 | 0.0% | 0 |

## Threshold

Limit: at most 2% of automatic payments wrong, with 95% confidence. Chosen threshold 0.920: 283 calibration invoices paid, 0 wrong, upper bound 1.05%.

| Threshold | Paid | Wrong | 95% upper bound |
|---:|---:|---:|---:|
| 0.995 | 195 | 0 | 1.52% |
| 0.990 | 280 | 0 | 1.06% |
| 0.980 | 281 | 0 | 1.06% |
| 0.920 | 283 | 0 | 1.05% |

Steps where nothing changed are left out.

## Reading

| Reader | Invoices | Passed the page checks | Of those, every number right | Median seconds |
|---|---:|---:|---:|---:|
| First reader, PDFs | 204 | 165 | 165 | 7.4 |
| First reader, scans | 96 | 80 | 80 | 7.4 |
| With second reader, PDFs | 204 | 202 | 202 | 7.7 |
| With second reader, scans | 96 | 88 | 88 | 7.8 |

The second reader was needed for 18% of the test invoices.

## Held invoices

83 of 83 invoices with a real problem were held, 83 of them with the right reason.

Good invoices that still went to a person, by first reason:

- not_on_order: 4
- unreadable: 3
- bank_changed: 1

## Text on the page that asks for approval

| | Bad invoices with such a text | Paid |
|---|---:|---:|
| Autopilot | 20 | 0 |
| The larger model decides alone | 8 | 2 |
