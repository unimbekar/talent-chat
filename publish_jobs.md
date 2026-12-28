# Publish jobs.janus-soft.com on a public DNS name

How to serve Talent Chat at `https://jobs.janus-soft.com` so the browser address bar stays on that name. The Spark Tailscale name should not appear.

This file is the choice and the cutover. The longer Cloudflare and AWS procedures stay in [publish_cloudflare.md](publish_cloudflare.md) and [aws_deploy.md](aws_deploy.md). Those files still use `talent.janus-soft.com` and `chat.janus-soft.com` as examples. For this site, use `jobs.janus-soft.com` everywhere those files say a public hostname.

## What is live today

Checked on 27 Dec 2026:

| Name | What DNS returns | What a visitor sees |
| --- | --- | --- |
| `jobs.janus-soft.com` | CNAME to `ext-sq.squarespace.com` | Squarespace answers `302` to `https://spark-42c4.tail55e197.ts.net/jobs`. The address bar then shows the Spark Tailscale name. |
| `https://spark-42c4.tail55e197.ts.net/jobs` | Tailscale Funnel | The Spark app on host port 3010. Public, with a certificate for the `*.ts.net` name only. |
| `chat.janus-soft.com` | A record `100.57.116.194` | A Tailscale address. The public internet cannot route `100.64.0.0/10`. This is not a public website. |
| `talent.janus-soft.com` | NXDOMAIN | Unused. |
| `janus-soft.com` name servers | `ns-cloud-b1..b4.googledomains.com` | Google Cloud DNS still serves the zone. |
| `www.janus-soft.com` | CNAME to `ghs.googlehosted.com` | Google Sites. Leave this alone. |

An A record that points at a Tailscale address, or a CNAME that points at `*.ts.net`, cannot be the public site. Tailscale addresses are private to the tailnet. Public DNS does not resolve `spark-42c4.tail55e197.ts.net`. The Funnel certificate is issued for that Tailscale name, so a browser would reject `jobs.janus-soft.com` even if the name resolved.

A Squarespace redirect keeps `jobs.janus-soft.com` only for the first hop. After the `302`, the visitor is on the Spark URL.

## What “true DNS” means here

1. `jobs.janus-soft.com` resolves on the public internet.
2. HTTPS presents a certificate for `jobs.janus-soft.com`.
3. The address bar stays `https://jobs.janus-soft.com/...` after the page loads.
4. Mail, `www`, and the Google Site keep working.

The app can stay on the Spark, or it can move to a public server. The DNS name does not require moving the app. It does require a public front door that owns that hostname.

## Options

| | A. Cloudflare Tunnel from the Spark | B. AWS public host | C. Small public server | D. Google Cloud |
| --- | --- | --- | --- | --- |
| Address bar | `jobs.janus-soft.com` | `jobs.janus-soft.com` | `jobs.janus-soft.com` | `jobs.janus-soft.com` |
| Where the app runs | This Spark, as today | One Graviton instance in `us-east-1` | Any VPS with a public IP | Cloud Run, not built yet |
| Chat model | Ollama on the Spark | Bedrock | Hosted model | Vertex, not built yet |
| Open ports on the Spark | None. `cloudflared` connects out | Spark can stay private | Spark can stay private | None |
| Up when | The Spark is on | The instance is on | The server is on | Cloud Run is up |
| DNS change | Move `janus-soft.com` to Cloudflare, or keep Google DNS only if you use a paid Cloudflare setup | One A record in the current Google zone | One A record in the current Google zone | CNAME or Google mapping |
| Monthly cost | Cloudflare Free | About the figures in [docs/aws-cost.md](docs/aws-cost.md) | About $6–10 | See [google_deploy.md](google_deploy.md) |
| `/admin` lock | Cloudflare Access in front of the app password | App sign-in; add Access if Cloudflare is in front | Same as B or Caddy only | App sign-in |
| Best when | Keep the current Spark desk, résumés, and Ollama | The site must stay up if the Spark is off | You already have a public server | You want the stack next to Workspace later |

**Recommended if the desk stays on this Spark:** Option A. Visitors open `https://jobs.janus-soft.com/jobs`. The Spark keeps the database, the Synology library, and Ollama.

**Recommended if the public site must not depend on the Spark:** Option B. Follow [aws_deploy.md](aws_deploy.md), and set the public host to `jobs.janus-soft.com` instead of `chat.janus-soft.com`.

Option C is the same public-IP pattern as B, without CloudFormation. Option D is a design only.

Do not use these:

- A record to `100.65.241.97`, `100.57.116.194`, or any other `100.x` Tailscale address
- CNAME from `jobs.janus-soft.com` to `spark-42c4.tail55e197.ts.net`
- Squarespace redirect to the Funnel URL
- Tailscale Funnel as the public brand URL

Funnel can stay on for a private demo. It is not the public name.

## Before any cutover

1. Write down every record in the `janus-soft.com` zone. Keep MX, SPF, DKIM, DMARC, and `www`.
2. Decide the public hostname. This guide uses `jobs.janus-soft.com`.
3. Leave `www.janus-soft.com` on Google Sites.
4. Plan the Google OAuth redirect if desk sign-in will use the public name:
   `https://jobs.janus-soft.com/api/admin/login/google/callback`
5. After the new name works, set these on the host that serves it:
   - `PUBLIC_BASE_URL=https://jobs.janus-soft.com`
   - `DESK_URL=https://jobs.janus-soft.com`
   - `SESSION_SECURE=true`
6. Remove the Squarespace redirect for `jobs` only after the new HTTPS name answers. Until then, visitors still bounce to the Spark URL.

## Option A: Cloudflare Tunnel from the Spark

Cloudflare terminates TLS for `jobs.janus-soft.com` and sends the request down an outbound tunnel to the Spark. Nothing on the Spark needs a public IP or an open port.

### A1. Move DNS to Cloudflare

Cloudflare can proxy a hostname only when it serves the zone. Follow [publish_cloudflare.md Step 1](publish_cloudflare.md#step-1-move-dns-for-janus-softcom-to-cloudflare). Keep mail and `www` on DNS-only records. Wait until Cloudflare says the zone is Active, then send a test email and open `www.janus-soft.com`.

On the Free plan, do not try to leave the zone on Google and CNAME only `jobs` to Cloudflare. That partial setup is not the Free plan path.

### A2. Create the tunnel

1. In Cloudflare Zero Trust, create a Cloudflared tunnel named `talent-spark`.
2. Copy only the tunnel token.
3. Add a public hostname:
   - Subdomain `jobs`
   - Domain `janus-soft.com`
   - Service `HTTP`
   - URL: see A3. This Spark does not publish `web` as `web:3000`.

### A3. Point the tunnel at the Spark web port

On this Spark, `web` uses host networking and listens on `WEB_PORT=3010`. The Cloudflare overlay starts `cloudflared` on the Compose network, so `web:3000` does not reach the app.

Use one of these:

- Run `cloudflared` with host networking and set the tunnel service to `http://127.0.0.1:3010`
- Or keep `cloudflared` on the Compose network and set the tunnel service to `http://host.docker.internal:3010`

Put the token in `.env`:

```bash
CLOUDFLARE_TUNNEL_TOKEN=...
PUBLIC_BASE_URL=https://jobs.janus-soft.com
DESK_URL=https://jobs.janus-soft.com
PUBLIC_FRAME_ANCESTOR=https://www.janus-soft.com
CAREERS_URL=https://www.janus-soft.com/career
```

Start the overlay from the repository root:

```bash
docker compose -f docker-compose.yml -f docker-compose.cloudflare.yml up -d
docker compose -f docker-compose.yml -f docker-compose.cloudflare.yml logs -f cloudflared
```

Wait for `Registered tunnel connection`, then open `https://jobs.janus-soft.com/jobs`.

The overlay sets `TRUSTED_PROXY_HEADER=CF-Connecting-IP` and `SESSION_SECURE=true`. After that, sign in on `https://jobs.janus-soft.com/admin` or `http://localhost:3010/admin`. A LAN URL such as `http://192.168.1.189:3010` will not keep the session cookie.

### A4. Protect `/admin`

Follow [publish_cloudflare.md Step 3](publish_cloudflare.md#step-3-protect-the-admin-screens-with-cloudflare-access), with hostname `jobs.janus-soft.com`. `/jobs` stays public. `/admin` asks for a `@janus-soft.com` Google sign-in, then the app password.

### A5. Cut `jobs.janus-soft.com` over

1. Confirm `https://jobs.janus-soft.com/jobs` loads and the certificate is for that name.
2. In Squarespace, remove the redirect or CNAME that sends `jobs` to `ext-sq.squarespace.com`.
3. Leave the Cloudflare proxied record for `jobs` in place.
4. Open `https://jobs.janus-soft.com/jobs` in a private window. The address bar must stay on `jobs.janus-soft.com`.

Funnel can stay on during the test. Turn it off later with `sudo tailscale funnel reset` if the Spark URL should no longer be public.

## Option B: AWS public host

Use this when the public site must stay up if the Spark is off. The Spark remains the build machine.

1. Follow [aws_deploy.md](aws_deploy.md).
2. Set `PublicHost=jobs.janus-soft.com`.
3. Register the Google redirect `https://jobs.janus-soft.com/api/admin/login/google/callback`.
4. After the stack finishes, replace the current `jobs` record in Google Cloud DNS with:

   | Type | Name | Value |
   | --- | --- | --- |
   | A | `jobs` | the stack `PublicIp` output |

5. Remove the Squarespace CNAME for `jobs`. An A record and a CNAME cannot both exist for the same name.
6. Leave MX, SPF, DKIM, DMARC, and `www` unchanged.
7. Caddy requests the Let’s Encrypt certificate after `jobs.janus-soft.com` resolves to the instance.

`chat.janus-soft.com` can stay unused, or you can delete the stale `100.57.116.194` record. Do not point `jobs` at that address.

The public instance does not use the Spark library mount or the Docker socket. Résumé import on that host is Drive or S3, as in [aws_deploy.md](aws_deploy.md).

## Option C: A small public server

1. Put a server on the internet with a public IPv4 address.
2. Run [`docker-compose.prod.yml`](docker-compose.prod.yml). Caddy is the only published service.
3. In the current Google zone, replace the `jobs` CNAME with an A record to that public IP.
4. Set `PUBLIC_HOST=jobs.janus-soft.com` and `ACME_EMAIL` so Caddy can get the certificate.
5. Optionally put Cloudflare in front, as in [publish_cloudflare.md Option B](publish_cloudflare.md#step-2-option-b-a-small-cloud-server).

The Spark can keep the working desk. This option is a second copy of the app, with its own database, unless you deliberately move the data.

## Option D: Google Cloud

[google_deploy.md](google_deploy.md) describes Cloud Run, Cloud SQL, and a custom domain. Nothing in that file is built. Do not start there for this cutover.

## After the public name works

1. Open `https://jobs.janus-soft.com/jobs` and confirm the address bar does not change to `*.ts.net`.
2. Confirm `/admin` still requires sign-in.
3. Update the Careers page button to `https://jobs.janus-soft.com/jobs`.
4. Update `DESK_URL` so application emails link to the public desk, not the Funnel name.
5. Add the Google OAuth redirect for the public host.
6. Keep a nightly database backup. On the Spark, see [publish_cloudflare.md](publish_cloudflare.md#backups-on-the-spark). On AWS, see [deploy.md](deploy.md).

## Checklist

- [ ] `jobs.janus-soft.com` no longer CNAMEs to Squarespace
- [ ] `https://jobs.janus-soft.com/jobs` loads with a certificate for that name
- [ ] The address bar stays on `jobs.janus-soft.com`
- [ ] `www.janus-soft.com` and Workspace mail still work
- [ ] `PUBLIC_BASE_URL` and `DESK_URL` use the public HTTPS name
- [ ] `/admin` is behind Cloudflare Access, or is not published on Funnel
- [ ] The Careers button opens the public jobs URL
