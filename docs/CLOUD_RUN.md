# Hosting Kilndesigner on Google Cloud Run (`kilndesigner.glazecalcapp.com`)

Kilndesigner can run as a single container on **Google Cloud Run** (`linux/amd64`), serving both the FastAPI backend (`/api/*`) and the built Vite client (`/`), paired with a serverless PostgreSQL database (such as Neon) and an optional Google Cloud Storage bucket mounted at `/data`.

```
visitor's browser ──HTTPS (Google-managed TLS)──▶ Cloud Run (kilndesigner, 2 vCPU / 2 GiB, max-instances=1)
                                                       ├── Uvicorn + FastAPI (/api/* + web/dist SPA + InlineRunner)
                                                       ├── /data ──▶ GCS bucket (Cloud Run Gen2 volume mount)
                                                       └── SQLAlchemy asyncpg ──▶ Managed Postgres (Neon free tier)
```

Why this architecture fits alongside `glazecalc` and `dci-tailor`:
- **Zero impact on `glazecalcapp.com` EC2 (`t4g.small`):** Firing simulations and Cantera/Embree/SUNDIALS compute run completely off the EC2 host.
- **Prebuilt `linux/amd64` Python wheels:** Every scientific dependency in `uv.lock` (`embreex`, `scikit-sundae`, `cantera`, `pyarrow`, `duckdb`) installs directly from prebuilt wheels without ARM64 compilation or workarounds.
- **Scale-to-zero billing:** `--min-instances=0 --max-instances=1` keeps idle cost at $0 and caps worst-case instance count at 1. (`--no-cpu-throttling` keeps `InlineRunner` background builds/simulations running cleanly between frontend status polls while still scaling to zero after idle.)

---

## Cost Overview

| Piece | Free / Low-Cost Tier | Notes |
|---|---|---|
| Cloud Run (`us-central1`, 2 vCPU, 2 GiB) | Monthly free allowance + pay-per-active-second | Scales to 0 when idle; `--max-instances=1` prevents runaway scaling |
| Neon Postgres (Free tier) | 0.5 GB storage, auto-suspend | Wakes in ~0.5 s; `cloud-run-entrypoint.sh` retries migrations 3x on cold start |
| Cloud Storage (`/data` volume) | Standard storage (~$0.02/GB/mo) | Holds `.glb`, `.step`, `.dxf`, `.pdf`, and firing `.parquet` outputs across cold starts |
| Artifact Registry (`us-central1`) | 0.5 GB free, then ~$0.10/GB/mo | Cleanup policy keeps only the newest 2 images |
| Secret Manager | First 6 active secret versions free | Holds `kilndesigner-database-url` (+ optional Basic Auth secrets) |

Set a **$5 billing budget alert** in Google Cloud Billing before creating resources.

---

## Part 1: One-Time Google Cloud & Database Setup

### 1. Create a Google Cloud Project and Enable APIs

Create a project (for example `kilndesigner-prod`) in the Google Cloud Console, link a billing account, and add a $5 budget alert. Then run in Cloud Shell (or local `gcloud`):

```bash
PROJECT_ID=kilndesigner-prod   # replace with your exact project ID
REGION=us-central1             # tier-1 region; supports Cloud Run domain mapping

gcloud config set project "$PROJECT_ID"
gcloud config set run/region "$REGION"
gcloud services enable \
  run.googleapis.com \
  artifactregistry.googleapis.com \
  secretmanager.googleapis.com \
  iamcredentials.googleapis.com
```

### 2. Provision Serverless Postgres (Neon)

1. Create a free Postgres project in **Neon** (`us-east` or `us-west`, Postgres 16+).
2. Copy the connection string (`postgresql://USER:PASSWORD@ep-...neon.tech/neondb?sslmode=require`).
   *(Kilndesigner's `normalize_database_url` automatically translates `postgres://` / `postgresql://`, `sslmode`, and `channel_binding` query parameters into `postgresql+asyncpg://` + `connect_args`.)*
3. Store it in GCP Secret Manager:

```bash
printf '%s' 'postgresql://USER:PASSWORD@ep-...neon.tech/neondb?sslmode=require' | \
  gcloud secrets create kilndesigner-database-url --data-file=-
```

*(Prefix the command with a space so the connection string is omitted from shell history.)*

### 3. Artifact Registry, Optional `/data` Bucket, Service Accounts & WIF

```bash
PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')

# 1. Docker repository (keep only the newest 2 images to minimize storage cost)
gcloud artifacts repositories create kilndesigner \
  --repository-format=docker \
  --location="$REGION"

cat > cleanup-policy.json <<'JSON'
[
  {"name": "keep-newest-2", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 2}},
  {"name": "delete-the-rest", "action": {"type": "Delete"}, "condition": {"tagState": "any"}}
]
JSON
gcloud artifacts repositories set-cleanup-policies kilndesigner \
  --location="$REGION" \
  --policy=cleanup-policy.json \
  --no-dry-run

# 2. Optional persistent GCS bucket mounted at /data for built DXF/PDF/GLB/Parquet artifacts
#    (hierarchical namespace makes _atomic_dir directory renames native and atomic over GCS FUSE)
DATA_BUCKET="kilndesigner-data-${PROJECT_ID}"
gcloud storage buckets create "gs://${DATA_BUCKET}" \
  --location="$REGION" \
  --uniform-bucket-level-access \
  --enable-hierarchical-namespace

# 3. Runtime service account (least privilege: read database secret + optional data bucket)
gcloud iam service-accounts create kilndesigner-run --display-name="Kilndesigner Cloud Run runtime"
RUN_SA="kilndesigner-run@${PROJECT_ID}.iam.gserviceaccount.com"

gcloud secrets add-iam-policy-binding kilndesigner-database-url \
  --role=roles/secretmanager.secretAccessor \
  --member="serviceAccount:${RUN_SA}"

gcloud storage buckets add-iam-policy-binding "gs://${DATA_BUCKET}" \
  --role=roles/storage.objectUser \
  --member="serviceAccount:${RUN_SA}"

# 4. Keyless GitHub Actions Workload Identity Federation (restricted strictly to AaronFilson/kilndesigner main)
gcloud iam workload-identity-pools create github --location=global --display-name=GitHub
gcloud iam workload-identity-pools providers create-oidc kilndesigner \
  --location=global \
  --workload-identity-pool=github \
  --issuer-uri=https://token.actions.githubusercontent.com \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
  --attribute-condition="assertion.repository == 'AaronFilson/kilndesigner' && assertion.ref == 'refs/heads/main' && assertion.job_workflow_ref == 'AaronFilson/kilndesigner/.github/workflows/deploy-cloud-run.yml@refs/heads/main'"

gcloud iam service-accounts create kilndesigner-deploy --display-name="Kilndesigner GitHub deployer"
DEPLOY_SA="kilndesigner-deploy@${PROJECT_ID}.iam.gserviceaccount.com"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${DEPLOY_SA}" --role=roles/run.admin --condition=None
gcloud artifacts repositories add-iam-policy-binding kilndesigner \
  --location="$REGION" --member="serviceAccount:${DEPLOY_SA}" --role=roles/artifactregistry.writer
gcloud iam service-accounts add-iam-policy-binding "$RUN_SA" \
  --member="serviceAccount:${DEPLOY_SA}" --role=roles/iam.serviceAccountUser
gcloud iam service-accounts add-iam-policy-binding "$DEPLOY_SA" \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/attribute.repository/AaronFilson/kilndesigner"

echo "GCP_PROJECT=${PROJECT_ID}"
echo "GCP_REGION=${REGION}"
echo "GCP_DATA_BUCKET=${DATA_BUCKET}"
echo "GCP_WIF_PROVIDER=projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/providers/kilndesigner"
echo "GCP_DEPLOY_SA=${DEPLOY_SA}"
```

### 4. Optional HTTP Basic Auth Gate (Recommended Before Public Launch)

Hosted Cloud Run deployments enable built-in user accounts via `KILNDESIGNER_AUTH_REQUIRED=true` (see Part 4). If you also want a whole-site password gate in front of public self-signup during private beta testing, store Basic Auth credentials in Secret Manager and set `KILNDESIGNER_BASIC_AUTH=true` in GitHub Repository Variables (`GET /api/health` remains open for Cloud Run health probes):

```bash
printf '%s' 'studio' | gcloud secrets create kilndesigner-basic-auth-user --data-file=-
openssl rand -hex 20 | tr -d '\n' | gcloud secrets create kilndesigner-basic-auth-password --data-file=-

for s in kilndesigner-basic-auth-user kilndesigner-basic-auth-password; do
  gcloud secrets add-iam-policy-binding "$s" \
    --role=roles/secretmanager.secretAccessor \
    --member="serviceAccount:${RUN_SA}"
done
```

If Basic Auth is enabled, also add `SMOKE_USER` and `SMOKE_PASSWORD` secrets to the GitHub `smoke` environment so CI smoke tests can sign in.

---

## Part 2: GitHub Repository Variables & Environments

In **Settings → Secrets and variables → Actions → Variables**, add:

| Variable | Required | Value |
|---|---|---|
| `GCP_PROJECT` | Yes | Project ID printed above |
| `GCP_REGION` | No | `us-central1` (default) |
| `GCP_WIF_PROVIDER` | Yes | Printed above |
| `GCP_DEPLOY_SA` | Yes | Printed above |
| `GCP_DATA_BUCKET` | Optional | `kilndesigner-data-<project>` (persists `/data` in GCS) |
| `KILNDESIGNER_DOMAIN` | Optional | `kilndesigner.glazecalcapp.com` (set once subdomain is mapped) |
| `KILNDESIGNER_BASIC_AUTH` | Optional | `true` (if you created the Basic Auth secrets above) |

Create two GitHub **Environments** under **Settings → Environments**:
1. `smoke` — restrict deployment branches to `main`; no required reviewers (add `SMOKE_USER` / `SMOKE_PASSWORD` environment secrets only if Basic Auth is enabled).
2. `production` — restrict deployment branches to `main`; check **Required reviewers** and add yourself so every Cloud Run traffic promotion waits for one approval click after smoke tests pass.

Run **Actions → Deploy Cloud Run → Run workflow** on `main` to deploy the initial revision and obtain the `https://kilndesigner-....a.run.app` service URL.

---

## Part 3: Mapping a `glazecalcapp.com` Subdomain in AWS Route 53

Giving Kilndesigner a clean subdomain such as **`kilndesigner.glazecalcapp.com`** (or `kiln.glazecalcapp.com`) keeps it completely separate from:
- `glazecalcapp.com` & `www.glazecalcapp.com` (EC2 Nginx -> `:3000`)
- `dci-tailor.glazecalcapp.com` (EC2 Nginx -> `:3002`)
- `mail.glazecalcapp.com` & apex SES `MX` / `TXT` mail records

No EC2 security group, Nginx config, or Certbot change is needed. Google Cloud Run issues and renews the TLS certificate automatically.

### Step 1: Verify `glazecalcapp.com` Ownership in Google

1. Run:
   ```bash
   gcloud domains verify glazecalcapp.com
   ```
   Google opens Search Console / domain verification and gives you a `TXT` token such as `google-site-verification=<TOKEN>`.
2. Find your Route 53 Hosted Zone ID for `glazecalcapp.com`:
   ```bash
   ZONE_ID=$(aws route53 list-hosted-zones-by-name --dns-name glazecalcapp.com \
     --query "HostedZones[0].Id" --output text | sed 's|/hostedzone/||')
   echo "ZONE_ID=$ZONE_ID"
   ```
3. Check whether an apex `TXT` record already exists (`"v=spf1 -all"` is normally there for SES!). **Do not overwrite existing apex `TXT` strings** — include the existing values alongside the Google verification string when updating the `glazecalcapp.com` `TXT` record in Route 53, then click **Verify** in Google Search Console.

### Step 2: Create the Cloud Run Domain Mapping (`us-central1`)

Once the Cloud Run service `kilndesigner` has been deployed at least once:

```bash
gcloud beta run domain-mappings create \
  --service=kilndesigner \
  --domain=kilndesigner.glazecalcapp.com \
  --region=us-central1

gcloud beta run domain-mappings describe \
  --domain=kilndesigner.glazecalcapp.com \
  --region=us-central1
```

Cloud Run returns a `CNAME` target (typically `ghs.googlehosted.com.`).

### Step 3: Add the Route 53 `CNAME` Record

Point `kilndesigner.glazecalcapp.com` to the target returned by `domain-mappings describe`:

```bash
cat > route53-kilndesigner.json <<'JSON'
{
  "Comment": "Map kilndesigner.glazecalcapp.com to Google Cloud Run",
  "Changes": [
    {
      "Action": "UPSERT",
      "ResourceRecordSet": {
        "Name": "kilndesigner.glazecalcapp.com",
        "Type": "CNAME",
        "TTL": 300,
        "ResourceRecords": [
          {"Value": "ghs.googlehosted.com."}
        ]
      }
    }
  ]
}
JSON

aws route53 change-resource-record-sets \
  --hosted-zone-id "$ZONE_ID" \
  --change-batch file://route53-kilndesigner.json
```

### Step 4: Wait for Managed Certificate and Update GitHub Variable

Check status until `CertificateReady` is `True` (usually 15 minutes, up to 24 hours max):

```bash
gcloud beta run domain-mappings describe \
  --domain=kilndesigner.glazecalcapp.com \
  --region=us-central1 \
  --format='value(status.conditions)'
```

Then set GitHub Repository Variable `KILNDESIGNER_DOMAIN=kilndesigner.glazecalcapp.com` and verify:

```bash
python3 scripts/cloud_run_smoke.py https://kilndesigner.glazecalcapp.com
```

---

## Operations: Logs & Rollback

```bash
# Stream/read recent logs
gcloud run services logs read kilndesigner --region=us-central1 --limit=100

# List revisions and roll back immediately to a known-good revision
gcloud run revisions list --service=kilndesigner --region=us-central1
gcloud run services update-traffic kilndesigner --region=us-central1 --to-revisions=REVISION_NAME=100
```

---

## Part 4: User Accounts, Landing Page, and Staging (`kilndesigner-staging`)

Hosted Cloud Run deployments set `KILNDESIGNER_AUTH_REQUIRED=true` while leaving local/self-hosted installs unchanged (`KILNDESIGNER_AUTH_REQUIRED=false` by default):

- **`/` (Landing page):** Public overview of Kilndesigner and Engine v2 with contextual actions (`Create account` / `Sign in` when signed out under hosted auth; `Open your designs` when signed in).
- **`/signup` & `/signin`:** Account registration and email/password sign-in backed by stdlib `scrypt` password hashes (`app_user`) and database-backed `HttpOnly`, `SameSite=Lax`, `Secure` session cookies (`user_session`), scoped per user via `design.owner_id` (Alembic migration `0003`).
- **`/designs`:** Personal saved designs workspace; returns `401` to anonymous callers when `KILNDESIGNER_AUTH_REQUIRED=true`.
- **Optional pre-launch gate (`KILNDESIGNER_BASIC_AUTH`):** While testing privately, setting `KILNDESIGNER_BASIC_AUTH=true` keeps HTTP Basic Auth in front of the service; flip `KILNDESIGNER_BASIC_AUTH=false` when ready for open self-signup.
- **Reverse-proxy IP trust (`KILNDESIGNER_TRUST_PROXY_HOPS`):** Cloud Run workflows set `KILNDESIGNER_TRUST_PROXY_HOPS=1` (without `--forwarded-allow-ips="*"`) so rate limiters read the rightmost Cloud Run ingress hop rather than spoofable client headers. Keep `0` for direct local access, `1` for a single reverse proxy (Cloud Run or Nginx), or `2` behind a CDN + load balancer.
- **Operator password reset:** While email recovery is out of scope, reset a locked-out account (and revoke its active sessions) via `kilndesigner-admin`:

  ```bash
  printf '%s\n' 'new-strong-password' | \
    KILNDESIGNER_DATABASE_URL="$DATABASE_URL" \
    kilndesigner-admin reset-password --email potter@studio.org --password-stdin
  ```

### Staging Environment

A separate Cloud Run service (`kilndesigner-staging`) uses an isolated Neon `staging` branch (`kilndesigner-staging-database-url`), its own GCS bucket (`GCP_STAGING_DATA_BUCKET`), and `KILNDESIGNER_SITE_LABEL=staging` (banner in the UI plus `X-Robots-Tag: noindex, nofollow` and `<meta name="robots" content="noindex, nofollow">`).

Trigger `.github/workflows/deploy-staging.yml` (**Actions -> Deploy Staging to Cloud Run -> Run workflow**) from any branch to test changes before merging to `main`. Required repository variables:

- `GCP_STAGING_WIF_PROVIDER` (GitHub repository WIF provider allowing any ref in this repo)
- `GCP_STAGING_DEPLOY_SA` (`kilndesigner-staging-deploy@<PROJECT>.iam.gserviceaccount.com`)
- `GCP_STAGING_DATA_BUCKET` (staging GCS bucket name)
- `KILNDESIGNER_STAGING_BASIC_AUTH` (`true` to gate staging behind Basic Auth, `false` otherwise)

Environment secrets on GitHub environment `staging`: `SMOKE_USER` and `SMOKE_PASSWORD` (matching the Basic Auth secret when enabled).
```
