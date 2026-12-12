# Gate 2: private restored copy for the data safety audit

Status: **in progress. Step 1 done and verified.** Written 7 December 2026.

## Goal

A temporary, private copy of `jackpotsworld-db` to run
`backend/scripts/production_data_safety_audit.sql` against. Production is never
queried. Running the audit SQL is Gate 3 and needs its own go-ahead.

## Decisions

| Choice | Recommendation | Why |
|---|---|---|
| Source | Point-in-time restore, **latest restorable time** | Current data, and no new snapshot of production |
| Who creates it | You, in the console with your admin login | `jpw-audit-readonly` stays read-only |
| Network | Private, in its own new security group | No internet address on the copy |
| Access | EC2 Instance Connect (browser) on the app server; `psql` runs there in a throwaway container | No `.pem` key is available for a tunnel |
| Password | New master password on the copy only | The production password is never used |

## Cost and impact

- Rough estimate: **under USD 1** if deleted the same day (`db.t4g.micro`, 20 GiB gp3).
  Check the console's own estimate before creating.
- Production is not restarted or modified. The app server gets one browser session,
  a `postgres:18-alpine` image and a temporary folder, all removed afterwards.
- The copy holds **real customer data**. Delete it the same day.

## Before you start

- You can open the app server with EC2 > Instances > Connect.

## Steps

### 1. Security group (EC2 > Security Groups > Create)

- Name `jpw-audit-restore-sg`, VPC `vpc-0a367177f9e27bce5`.
- One inbound rule: PostgreSQL 5432, source `jackpotsworld-app-sg`
  (`sg-0901cc28fd6624733`). No IP addresses.

### 2. Restore (RDS > Databases > jackpotsworld-db > Actions > Restore to point in time)

| Field | Value |
|---|---|
| Restore time | Latest restorable time (write down the time shown) |
| DB instance identifier | `jpw-audit-restore` |
| Deployment | Single-AZ DB instance |
| Instance class | `db.t4g.micro` |
| Storage | gp3, 20 GiB |
| **Public access** | **No** |
| Security group | `jpw-audit-restore-sg` only. Remove `jackpotsworld-db-sg` and `default` |
| Parameter group | `default.postgres18` |
| Backup retention | 0 days, if offered |
| Deletion protection | Off |
| Monitoring extras | Off |

Stop if the screen shows Public access "Yes" or an estimate far above the one here.

### 3. Set a password on the copy

RDS > `jpw-audit-restore` > Modify > new master password > Apply immediately.
**Check the identifier at the top of the page says `jpw-audit-restore`.**
Do not paste the password into chat.

### 4. Check before connecting (I run this, read-only)

Confirm: available, not publicly accessible, encrypted, only the new security
group. Stop if any differ.

### 5. Put the audit script on the app server

Copy `backend/scripts/production_data_safety_audit.sql` into `~/jpw-audit/audit.sql`
in the browser terminal, and compare `sha256sum` with the local file.

## Gate 3 (separate approval): run the audit

In the app server's browser terminal. The password is typed, not stored in history.

```bash
read -rs -p "Copy password: " PGPASSWORD; export PGPASSWORD; echo
```

```bash
docker run --rm -e PGPASSWORD -e PGOPTIONS="-c default_transaction_read_only=on" -v ~/jpw-audit:/work:ro postgres:18-alpine psql "host=<restored-copy-endpoint> port=5432 dbname=jackpotsworldtours user=jpwadmin sslmode=require" -X -f /work/audit.sql > ~/jpw-audit/results.txt 2>&1
```

- Use the endpoint of `jpw-audit-restore`, **never** that of `jackpotsworld-db`.
- The database name and user come from the deployment guide, not from AWS.
- Q0 must show `read_only_session = on`. It also answers whether the data is at
  `0109_visa_callbacks`.
- Results hold booking references, gateway ids and amounts. Do not commit them.

## Cleanup (same day)

1. On the app server: `unset PGPASSWORD; rm -rf ~/jpw-audit; docker image rm postgres:18-alpine`.
2. RDS > `jpw-audit-restore` > Delete: **no** final snapshot, **do not** retain
   automated backups. Read the identifier twice before confirming.
3. Delete `jpw-audit-restore-sg`. Remove the temporary SSH rule for
   `ec2-instance-connect` from `jackpotsworld-app-sg`, if it was added.
4. Deactivate the `jpw-audit-readonly` access key.
5. I confirm with a read-only call that only the two original databases remain
   (before step 4).

## Not covered

- Production's public access, its five allowed IP addresses and its 1-day backup
  retention. These are separate changes to production.
- The SES user's permissions.

## Audit results (7 December 2026, restored copy)

Ran read-only against `jpw-audit-restore`, no errors. Schema `0109_visa_callbacks`.

| Check | Result |
|---|---|
| Razorpay payments, refunds, cancellations, unprocessed webhooks (Q2 to Q6b) | none |
| Payment providers present (Q1) | `hdfc`, `trustbrick`, none recorded |
| Booking supplier values (Q7a) | none recorded (100 flight, 48 hotel bookings) |
| Duffel bookings, cancellations, refunds (Q7b to Q8b) | none |
| Hotels (Q9a) | 7, all `seed`, no Hotelbeds codes |
| Stored-photo code still needed / `0110` guard passes (Q9e) | no / yes |

The data is as of the restore point. Provider dashboards (for example Razorpay
webhook settings) were not checked.
