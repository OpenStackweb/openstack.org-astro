import { independentFetch } from '../network/upstream.mjs';
import { safeSoftwareLink } from '../software/catalog.mjs';
import snapshot from '../companies/membership-snapshot.json' with { type: 'json' };
import profiles from '../companies/profiles.json' with { type: 'json' };

const endpoint =
  'https://openstackid-resources.openstack.org/api/public/v1/sponsored-projects/1?expand=sponsorship_types,sponsorship_types.supporting_companies,sponsorship_types.supporting_companies.company';
const tierKeys = new Map([
  [1, 'platinum'],
  [2, 'gold'],
  [3, 'silver'],
  [5, 'infraDonors'],
  [43, 'supporting'],
]);
const profileSlugs = new Set(profiles.map((profile) => profile.slug));

/** Summit owns membership; Tina owns the surrounding copy. */
export function companyMembership(payload) {
  if (payload?.id !== 1 || !Array.isArray(payload.sponsorship_types))
    throw new Error('Invalid membership catalogue');
  const tiers = {};
  for (const tier of payload.sponsorship_types) {
    const key = tierKeys.get(tier.id);
    if (!key) continue;
    if (Object.hasOwn(tiers, key) || !Array.isArray(tier.supporting_companies))
      throw new Error('Incomplete membership tier');
    const seen = new Set();
    tiers[key] = tier.supporting_companies.flatMap((entry) => {
      const company = entry.company;
      if (
        !company ||
        !Number.isInteger(company.id) ||
        typeof company.name !== 'string' ||
        !company.name.trim()
      )
        throw new Error('Incomplete membership company');
      // Membership in the sponsored project controls inclusion. The legacy
      // SilverStripe display_on_site flag is not managed in Summit Admin.
      if (seen.has(company.id)) return [];
      seen.add(company.id);
      // Preserve existing local profiles; new companies link to their public website
      // rather than an uncreated local profile. The Foundation page is a safe fallback.
      const href = profileSlugs.has(company.url_segment)
        ? `/community/supporting-organizations/profile/${encodeURIComponent(company.url_segment)}/`
        : safeSoftwareLink(company.url) || 'https://openinfra.org/members/';
      return [
        {
          id: company.id,
          name: company.name.trim(),
          href,
          logo: safeSoftwareLink(company.logo) || '',
        },
      ];
    });
  }
  if (Object.keys(tiers).length !== tierKeys.size)
    throw new Error('Incomplete membership catalogue');
  return tiers;
}

export function createCompanyMembershipLoader(fetcher = fetch, now = Date.now) {
  let members = snapshot,
    expires = 0,
    pending;
  return async () => {
    if (now() < expires) return members;
    if (pending) return pending;
    pending = (async () => {
      try {
        const response = await independentFetch(
          endpoint,
          {
            signal: AbortSignal.timeout(3000),
            cf: { cacheTtl: 300, cacheEverything: true },
          },
          fetcher,
        );
        if (!response.ok) throw new Error('Membership catalogue unavailable');
        members = companyMembership(await response.json());
        expires = now() + 300000;
      } catch {
        // Warm Workers retain last success; cold Workers use a reviewed public
        // snapshot. Retry shortly without turning a temporary outage into an empty page.
        expires = now() + 30000;
      }
      return members;
    })();
    try {
      return await pending;
    } finally {
      pending = undefined;
    }
  };
}
export const loadCompanyMembership = createCompanyMembershipLoader();
