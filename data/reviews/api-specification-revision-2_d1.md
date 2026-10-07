# api-specification-revision-2 (depth 1)

- IteraTeR intent: `None`
- quality label: `unknown`
- changed sentences: `12`

## Changed sentences

### 1. `replace` (ratio 0.922)

- **Before:** PAGE 1
Payment Service API Specification
Document ID: SPEC-PAY-001 Revision: 1 Date: 2026-09-15 Status: Approved Author: G.
- **After:** PAGE 1
Payment Service API Specification
Document ID: SPEC-PAY-001 Revision: 2 Date: 2026-10-06 Status: Draft Author: G.

### 2. `replace` (ratio 0.886)

- **Before:** Overview
The Payment Service exposes a REST API for processing customer payments, refunds, and payment method
management.
- **After:** Overview
The Payment Service exposes a REST API for processing customer payments, refunds, payment method
management, and subscription billing.

### 3. `replace` (ratio 0.851)

- **Before:** Endpoints
Method Path Description
POST /v1/payments Create a new payment
GET /v1/payments/{id} Retrieve payment details
POST /v1/refunds Create a refund
GET /v1/payment-methods List saved payment methods
DELETE /v1/payment-methods/{id} Remove a payment method
3.
- **After:** Endpoints
Method Path Description
POST /v1/payments Create a new payment
GET /v1/payments/{id} Retrieve payment details
POST /v1/refunds Create a refund
GET /v1/payment-methods List saved payment methods
DELETE /v1/payment-methods/{id} Remove a payment method
POST /v1/subscriptions Create a subscription
GET /v1/payments List payments with pagination
3.

### 4. `replace` (ratio 0.988)

- **Before:** Payment Creation
A payment is created by sending a POST  request to /v1/payments  with a JSON body containing:
amount  (integer, required): amount in minor units (e.g.
- **After:** Payment Creation
A payment is created by sending a POST  request to /v1/payments  with a JSON body containing:
amount  (integer, required): amount in major units (e.g.

### 5. `replace` (ratio 0.878)

- **Before:** cents)
currency  (string, required): ISO 4217 currency code, 3 characters
method_id  (string, required): identifier of a saved payment method
description  (string, optional): free-text description, max 280 characters
Example request:
{
"amount": 2500,
"currency": "NOK",
"method_id": "pm_123456",
"description": "Order #1042"
}
4.
- **After:** whole kroner)
currency  (string, required): ISO 4217 currency code, 3 characters
method_id  (string, required): identifier of a saved payment method
description  (string, optional): free-text description, max 140 characters
metadata  (object, optional): up to 10 key-value pairs for tracking
Example request:
{
"amount": 25.00,
"currency": "NOK",
"method_id": "pm_123456",
"description": "Order #1042"
}
4.

### 6. `replace` (ratio 0.316)

- **Before:** Code HTTP Status Meaning
invalid_amount 400 Amount is zero or negative
invalid_currency 400 Unknown or malformed currency
method_not_found 404 Payment method does not exist
insufficient_funds 402 Payment was declined by issuer
• 
• 
• 
•

PAGE 2
5.
- **After:** Code HTTP Status Meaning
invalid_amount 400 Amount is zero or negative
• 
• 
• 
• 
•

PAGE 2
Code HTTP Status Meaning
invalid_currency 400 Unknown or malformed currency
method_not_found 404 Payment method does not exist
insufficient_funds 402 Payment was declined by issuer
subscription_active 409 Subscription already exists for customer
5.

### 7. `replace` (ratio 0.984)

- **Before:** Rate Limits
Each API key is limited to 100 requests per minute.
- **After:** Rate Limits
Each API key is limited to 200 requests per minute.

### 8. `replace` (ratio 0.725)

- **Before:** Exceeding the limit returns HTTP 429.
- **After:** Exceeding the limit returns HTTP 429 with a Retry-
After  header.

### 9. `insert` (ratio 0.0)

- **After:** Webhooks must be verified with HMAC signatures.

### 10. `insert` (ratio 0.0)

- **After:** 7 .

### 11. `insert` (ratio 0.0)

- **After:** Pagination (New)
The GET /v1/payments  endpoint supports limit  (default 20, max 100) and starting_after
cursor parameters.

### 12. `insert` (ratio 0.0)

- **After:** Responses include a next_cursor  field when more results are available.

## Full before

PAGE 1
Payment Service API Specification
Document ID: SPEC-PAY-001 Revision: 1 Date: 2026-09-15 Status: Approved Author: G. Kallager
1. Overview
The Payment Service exposes a REST API for processing customer payments, refunds, and payment method
management.
2. Endpoints
Method Path Description
POST /v1/payments Create a new payment
GET /v1/payments/{id} Retrieve payment details
POST /v1/refunds Create a refund
GET /v1/payment-methods List saved payment methods
DELETE /v1/payment-methods/{id} Remove a payment method
3. Payment Creation
A payment is created by sending a POST  request to /v1/payments  with a JSON body containing:
amount  (integer, required): amount in minor units (e.g. cents)
currency  (string, required): ISO 4217 currency code, 3 characters
method_id  (string, required): identifier of a saved payment method
description  (string, optional): free-text description, max 280 characters
Example request:
{
"amount": 2500,
"currency": "NOK",
"method_id": "pm_123456",
"description": "Order #1042"
}
4. Error Handling
Errors are returned as JSON with an error  object containing code  and message .
Code HTTP Status Meaning
invalid_amount 400 Amount is zero or negative
invalid_currency 400 Unknown or malformed currency
method_not_found 404 Payment method does not exist
insufficient_funds 402 Payment was declined by issuer
• 
• 
• 
•

PAGE 2
5. Rate Limits
Each API key is limited to 100 requests per minute. Exceeding the limit returns HTTP 429.
6. Security
All requests must be made over HTTPS. Authentication uses bearer tokens in the Authorization  header.

## Full after

PAGE 1
Payment Service API Specification
Document ID: SPEC-PAY-001 Revision: 2 Date: 2026-10-06 Status: Draft Author: G. Kallager
1. Overview
The Payment Service exposes a REST API for processing customer payments, refunds, payment method
management, and subscription billing.
2. Endpoints
Method Path Description
POST /v1/payments Create a new payment
GET /v1/payments/{id} Retrieve payment details
POST /v1/refunds Create a refund
GET /v1/payment-methods List saved payment methods
DELETE /v1/payment-methods/{id} Remove a payment method
POST /v1/subscriptions Create a subscription
GET /v1/payments List payments with pagination
3. Payment Creation
A payment is created by sending a POST  request to /v1/payments  with a JSON body containing:
amount  (integer, required): amount in major units (e.g. whole kroner)
currency  (string, required): ISO 4217 currency code, 3 characters
method_id  (string, required): identifier of a saved payment method
description  (string, optional): free-text description, max 140 characters
metadata  (object, optional): up to 10 key-value pairs for tracking
Example request:
{
"amount": 25.00,
"currency": "NOK",
"method_id": "pm_123456",
"description": "Order #1042"
}
4. Error Handling
Errors are returned as JSON with an error  object containing code  and message .
Code HTTP Status Meaning
invalid_amount 400 Amount is zero or negative
• 
• 
• 
• 
•

PAGE 2
Code HTTP Status Meaning
invalid_currency 400 Unknown or malformed currency
method_not_found 404 Payment method does not exist
insufficient_funds 402 Payment was declined by issuer
subscription_active 409 Subscription already exists for customer
5. Rate Limits
Each API key is limited to 200 requests per minute. Exceeding the limit returns HTTP 429 with a Retry-
After  header.
6. Security
All requests must be made over HTTPS. Authentication uses bearer tokens in the Authorization  header.
Webhooks must be verified with HMAC signatures.
7 . Pagination (New)
The GET /v1/payments  endpoint supports limit  (default 20, max 100) and starting_after
cursor parameters. Responses include a next_cursor  field when more results are available.
