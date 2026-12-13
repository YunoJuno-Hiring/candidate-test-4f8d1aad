# Candidate Notes

## 1. What I Built and Why
I chose to complete task 2 - backend invoices implementation. It aligns closely with my current development experience - mostly backend systems - and allows me 
to demonstrate my general approach to programming - AI enabled with a focus on programming securely and defensively.
	
## 2. Key Implementation Notes

### Data Models
Three models: `BillingRun` (who billed which company, for which month) → `Invoice` (one per company, freelancer and month) → `InvoiceLine` (one per approved timesheet entry).

- **Assumption: an 8-hour work day (specified in models.py).** Contracts have a daily rate but timesheets are in hours, so I matched the frontend's existing estimate. Each line is rounded half-up to the penny, and the total is the sum of the lines.
- **Idempotency is enforced by the database.** A unique constraint on company, freelancer and month prevents duplicate invoices, even if two runs overlap. A one-to-one link from invoice line to timesheet entry prevents the same hours being billed twice.
- **Invoices are snapshots.** Names, emails, hours and rates are copied onto the invoice, so later changes to a contract, timesheet or profile don't alter it.
- **Billed records can't be deleted.** Foreign keys to companies, freelancers, users and timesheet entries use `PROTECT`, to keep the audit trail intact.
- **Email delivery is tracked per recipient.** Separate sent timestamps for the company and freelancer mean a failed email can be retried without emailing the other party again.
- **Trade-off: late approvals.** Hours approved after a month has been invoiced stay unbilled, as issued invoices don't change. They are easy to query, and supplementary invoices would be the next step.

### Idempotency and Email Failures
Invoices are committed first, then emailed. A mail failure can't undo an invoice, and nobody is emailed about an invoice that was rolled back.

- **If an email fails,** the invoice remains in the database, the error is logged, and the other emails still go out. The run returns `completed_with_email_failures`.
- **Running the month again is the retry.** It creates no duplicate invoices and only sends emails with no sent timestamp. This also covers a crash between saving the invoices and emailing them.
- **Overlapping runs don't double-send.** Each invoice is locked while its emails go out, and a second run skips it.
- **Trade-off: a duplicate email is possible, a silently lost one isn't.** If the process dies after sending but before the timestamp is saved, a retry sends that invoice's emails again. I preferred that to marking emails as sent before they are.
- **Limitations:** retries are manual and use the address saved on the invoice, so correcting a wrong address on a profile doesn't fix an existing invoice. Sending also happens during the request, so a large run would be slow. A background queue with automatic retries would be the next step.

### Blockers
- `task frontend` failed on a fresh clone because Vite wasn't installed. The task only runs `pnpm run dev`, and the README setup steps don't mention installing the frontend dependencies.
    - Fixed locally by running `pnpm --dir frontend install --frozen-lockfile` once inside the nix dev shell (`nix develop`), then `task frontend` as normal. No changes to the Vite config or any other project files were needed.

## 3. Workflow
- Pycharm community for code development
- Git for version control - committing frequently with small atomic changes for audibility and ease of rolling back
- Claude Code (command line, from within the IDE). This helped me identify and focus on key areas of the codebase and develop initial feature versions for deeper manual review.

## 4. Next Steps
If more time were available to work on the project, I would prioritize the following areas first:

- Prevent freelancers from approving their own hours
   - `PATCH /api/timesheets/<id>/` lets a freelancer set their own entry to `approved` and change its hours, and billing would then invoice it. This was there before my changes, but it now affects real invoices. Only company admins should be able to approve or reject, and entries should be locked once invoiced.
- Clearer errors on the Billing page
   - The page opens on the current month, which can't be billed until it ends. Running it shows "Billing run failed. Please try again." instead of the API's reason. I would show that reason and default to the previous month.
- Background email queue
   - Send invoice emails from a queue (e.g. AWS SQS) with a separate worker, so billing runs don't wait on the mail server. Failed emails would retry automatically, and repeated failures would go to a dead-letter queue. SQS can deliver a message more than once, so the worker would still check the sent timestamps before sending.
- On the invoice detail UI - show invoice information in a more user-friendly manner, rather than as raw JSON 
- Confirm whether billing runs for the current month are desired:
   - The current functionality prevents invoices for the current month from being generated. If this is expected, the existing code will need to be modified to allow for these
- Show email failures on the Billing page
   - The API returns `completed_with_email_failures`, but the page ignores it and shows a green success message. I would show a warning that running the month again resends the missed emails.
- Should be considered for later: VAT, multiple currencies, legal invoice numbering, credit notes and payment status.
- settings.py - security
    1. Move secrets out of the committed `settings.py` file. For production code, this is risky. To fix, remove the passwords from git, and rotate the password for the affected db.
    2. Enable either EmailUseTLS or EmailUseSSL to support secure communication of invoices
- seed.py - security
    1. Hardcoded password - confirm if this is safe to commit to git
- Deletes and auditability
   - As the models in billing, accounts, and contracts pertain to financial data that may need to be audited, we should consider implementing soft-deletes on these entities; so they are not displayed in the frontend, but are retained for any future purposes.
   - For retaining GDPR compliance on such soft-deletes, we could consider anonymising usernames after they have requested a deletion.