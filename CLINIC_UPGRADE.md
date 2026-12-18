# Upgrade a clinic installation to organization workspaces

Use this procedure only for the clinic schema in main at `9e4a1c3`. The upgrade runs offline. It needs a consistent source, an existing destination parent and a new private folder outside the source. Ordinary startup refuses to convert a clinic directory in place. Existing workspace installations follow [release and recovery](REVIEW.md#release-and-operations).

## Prepare and rehearse

1. Run `python -m unittest tests.test_clinics` and `python -m tests.browser_clinics` with the project's virtual environment. Both use disposable data.
2. Before an approved cutover, stop all writers and alert senders. Take a verified private backup of the full original installation, including any SQLite sidecar files, credentials and externally configured keys. Keep the original application version. Work from a consistent offline copy. Allow space for source, staging and backups.
3. Verify the clinic-to-file mapping independently. Old `clinic-<16 hex digits>.sqlite3` files have no internal organization ID. The converter checks the expected filenames and database integrity, but cannot detect two otherwise valid old files swapped before conversion. Never use untrusted input.
4. Supply the original `YOUR_TURN_STAFF_PASSWORD` if the default staff account relies on that environment value. Otherwise retain its original `staff-password.txt` when used. Keep the original `vapid.pem` or provide `YOUR_TURN_VAPID_KEY_FILE`. Configure separate strong `YOUR_TURN_SUPER_ADMIN_PASSWORD` and `YOUR_TURN_LOCAL_ADMIN_PASSWORD` values or collect their newly generated files privately. The old owner password does not grant platform access.
5. In a private directory with restricted filesystem permissions run the following, substituting your own paths.

```text
python -m your_turn.migrate_clinics /private/stopped-copy /private/workspaces
```

The converter reads the source databases in read-only mode, migrates copies, checks foreign keys and integrity, and publishes the new folder after validation. Keep `migration.json` private. It lists mappings and account states. A failed conversion leaves the original installation available for rollback.

## Verify before enabling service

- The main clinic uses `local`. Other clinics use their 16-character clinic key as their organization code. Each receives a separate workspace and the Standard plan without an expiry. Review entitlements before release. No invoices are created.
- Sign in as `platform` / `superadmin`. For each named clinic use **Manage → Replace setup code** to invite the verified organization owner as `admin`. Deliver each code privately. The local administrator uses the separate bootstrap credential. Once activated, organization administrators control staff invitations and password resets.
- Staff keep their password and enabled state. An existing staff login named `admin` is renamed to `admin.staff` or a unique alternative listed in the report. It keeps staff permissions. Disabled accounts remain disabled. Re-enable with a fresh invitation. Original browser sessions do not transfer.
- Compare ticket history, next numbers, active calls, counter names, categories, pending alerts and queue separation on an isolated rehearsal copy. Old closed visits are marked archived because the source did not distinguish completed visits from day-end closures. Keep the public origin and VAPID key stable for existing links and subscriptions. Old ticket paths continue to require their original unexpired bearer token. Replace all public room URLs with private links from the staff desk.
- Use the [Railway configuration](TECHNICAL_GUIDE.md#railway) only after approval. Point the new release at the converted directory. Keep users out until checks pass. Never run both installations against the same files. For rollback, stop the new service and restore the prior version with its original data and configuration. Reconcile any intervening writes before reopening.
