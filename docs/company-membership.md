# Supporting organization membership

The `/community/supporting-organizations/` roster is rendered by Astro in the
Cloudflare Worker from the public Summit sponsored-project 1 API. Summit owns
company membership tiers, names and logos. Tina owns
section headings and explanatory copy. No Netlify or Cloudflare redeploy is
required for normal membership updates.

`src/lib/server/company-membership.mjs` maps the stable sponsorship type IDs:
1 Platinum, 2 Gold, 3 Silver, 5 Infrastructure Donors, 43 Associate Members
(the existing internal section key is `supporting`). All companies in these membership tiers are included. The legacy SilverStripe
`display_on_site` flag is ignored because Summit Admin does not manage it.
Remove a company from its membership tier to remove it from this roster.
Existing imported company profiles retain their local links; new companies link
to their safe public website, falling back to the Foundation members page.

API responses and warm Worker results are cached for five minutes. A failed or
incomplete refresh retains the last successful result in that Worker and retries
after 30 seconds. Newly started Workers use the sanitized public snapshot in
`src/lib/companies/membership-snapshot.json` during an outage. That bundled fallback
is a deployment-time snapshot, not durable storage of every subsequent change.
Only public IDs, names, logo URLs and destination links are saved in the snapshot.

The regression tests cover new membership, tier moves/removals, legacy visibility flags,
unsafe URLs, concurrent loads, cache expiry and warm/cold outage fallback.
