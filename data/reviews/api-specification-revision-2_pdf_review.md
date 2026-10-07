# Review of api-specification-revision-2

- **Document:** api-specification-revision-2
- **Before PDF:** dataset/pdf/api-specification-revision-1.pdf
- **After PDF:** dataset/pdf/api-specification-revision-2.pdf
- **Comments:** dataset/comments/review-comments-revision-1.md
- **Generated:** 2026-10-07 09:14

## Summary
The revision improves clarity and completeness by adding relevant information such as subscription billing and pagination. However, some changes, like the number of characters allowed in the description, need adjustment.

## Review comments
1. **Person A:** The results in the abstract are hard to follow. The method wording is clumsy, but do not change the claim.
   - **Status:** ignored
   - **Where:** Not found in changes
2. **Person B:** Check that the new version still matches the template.
   - **Status:** partially implemented
   - **Where:** Not found in changes
3. **Person C:** Verify that the contents meaning is the same.
   - **Status:** partially implemented
   - **Where:** Not found in changes

## Changes
### Change 1 — keep
- **Where:** chapter: unknown; sentence: 1/18; page: unknown (plain text)
- **What changed:** Document ID and date updated
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (updated date and status)

### Change 2 — keep
- **Where:** chapter: unknown; sentence: 3/18; page: unknown (plain text)
- **What changed:** Added subscription billing to the overview
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (more comprehensive overview)

### Change 3 — keep
- **Where:** chapter: unknown; sentence: 5/18; page: unknown (plain text)
- **What changed:** Added subscription creation endpoint
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (more complete API specification)

### Change 4 — keep
- **Where:** chapter: Method Path Description; sentence: 6/18; page: unknown (plain text)
- **What changed:** Changed "minor units" to "major units" for amount
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (correct unit for amount)

### Change 5 — keep
- **Where:** chapter: Method Path Description; sentence: 7/18; page: unknown (plain text)
- **What changed:** Changed maximum length of description from 280 to 140 characters and added metadata
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (more accurate and flexible)

### Change 6 — keep
- **Where:** chapter: method_id  (string, required): identifier of a saved payment method; sentence: 9/18; page: unknown (plain text)
- **What changed:** Moved rate limits and exceeded limit handling to their own sections
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (improved organization and clarity)

### Change 7 — keep
- **Where:** chapter: method_not_found 404 Payment method does not exist; sentence: 10/18; page: unknown (plain text)
- **What changed:** Increased request limit from 100 to 200 per minute
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (more realistic limit)

### Change 8 — keep
- **Where:** chapter: method_not_found 404 Payment method does not exist; sentence: 11/18; page: unknown (plain text)
- **What changed:** Added Retry-After header to the exceeded limit response
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (more informative response)

### Change 9 — keep
- **Where:** chapter: method_not_found 404 Payment method does not exist; sentence: 15/18; page: unknown (plain text)
- **What changed:** Added webhooks verification requirement
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (completeness)

### Change 10 — keep
- **Where:** chapter: method_not_found 404 Payment method does not exist; sentence: 16/18; page: unknown (plain text)
- **What changed:** Added pagination support to the GET /v1/payments endpoint
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (more detailed)

### Change 11 — keep
- **Where:** chapter: method_not_found 404 Payment method does not exist; sentence: 17/18; page: unknown (plain text)
- **What changed:** Added next_cursor field to responses
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (more informative)

### Change 12 — keep
- **Where:** chapter: method_not_found 404 Payment method does not exist; sentence: 18/18; page: unknown (plain text)
- **What changed:** Added a note about responses including a next_cursor field
- **Before vs after:** After is better | Before is better | equivalent | mixed
- **Why this label:** After is better (more detailed)

## Flow
1. **Where:** Chapter 7. **Issue:** The rate limits section is now separate from the method descriptions. **Suggestion:** Consider merging them back for consistency.
2. **Where:** Chapter 11. **Issue:** The pagination section is inserted out of order. **Suggestion:** Place it before the description of the GET /v1/payments endpoint.

## Writing errors
1. **Where:** Chapter 4. **Issue:** "whole kroner)" should be "whole kroner". **Suggestion:** Correct the typo.

## Meaning changes
1. **Where:** Chapter 4. **Issue:** The description length for the POST /v1/payments endpoint is reduced from 280 to 140 characters. **Suggestion:** Ensure this aligns with the intended API design.

## Template and layout
1. **Where:** Chapter 7. **Issue:** The rate limits section is now separate from the method descriptions. **Suggestion:** Consider merging them back for consistency.

## Other notes
1. Ensure all webhooks-related requirements are clearly stated and consistent throughout the document.

## Revert recommendation
None of the changes need to be reverted. All changes improve the document's clarity and completeness.