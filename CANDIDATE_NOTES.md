# Candidate Notes

## 1. What Do You Want To Build and Why
Chose task 2 - backend invoices implementation. It aligns closely with my current development experience, and allows me 
to demonstrate my general approach to programming - a focus on defensive programming, ensuring application security
	
## 2. Key Implementation Notes

### Data Models
Three models: `BillingRun` (who billed which company, for which month) → `Invoice` (one per company, freelancer and month) → `InvoiceLine` (one per approved timesheet entry).

- **Idempotency is enforced by the database.** A unique constraint on company, freelancer and month prevents duplicate invoices, even if two runs overlap. A one-to-one link from invoice line to timesheet entry prevents the same hours being billed twice.
- **Invoices are snapshots.** Names, emails, hours and rates are copied onto the invoice, so later changes to a contract, timesheet or profile don't alter it.
- **Billed records can't be deleted.** Foreign keys to companies, freelancers, users and timesheet entries use `PROTECT`, to keep the audit trail intact.
- **Email delivery is tracked per recipient.** Separate sent timestamps for the company and freelancer mean a failed email can be retried without emailing the other party again.
- **Assumption: an 8-hour day.** Contracts have a daily rate but timesheets are in hours, so I matched the frontend's existing estimate. Each line is rounded half-up to the penny, and the total is the sum of the lines.
- **Trade-off: late approvals.** Hours approved after a month has been invoiced stay unbilled, as issued invoices don't change. They are easy to query, and supplementary invoices would be the next step.
- **Left out:** VAT, multiple currencies, legal invoice numbering, credit notes and payment status.

### Idempotency and Email Failures
Invoices are committed first, then emailed. A mail failure can't undo an invoice, and nobody is emailed about an invoice that was rolled back.

- **If an email fails,** the invoice stays, the error is logged, and the other emails still go out. The run returns `completed_with_email_failures`.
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
- Claude Code (command line, from within the IDE) to help me identify and focus on key areas of the codebase and develop initial feature versions for deeper manual review.

## 4. Next Steps
If more time were available to work on the project, I would prioritize the following areas first:

1. settings.py - security
    1. Move secrets out of the committed `settings.py` file. For production code, this is highly risky. To fix, remove the passwords from git, and rotate the password for the affected db.
    2. Enable either EmailUseTLS or EmailUseSSL to support secure communication of invoices
2. seed.py - security
    1. Hardcoded password - confirm if this is safe to commit to git
3. Admin site
   1. Admin doesn't seem to have permission to view anything...
4. Deletes and auditability
   - As the models in billing, accounts, and contracts pertain to financial data that may need to be audited, we should consider implementing soft-deletes on these entities; so they are not displayed in the frontend, but are retained for any future purposes.
   - For retaining GDPR compliance on such soft-deletes, we could consider anonymising usernames after they have requested a deletion.