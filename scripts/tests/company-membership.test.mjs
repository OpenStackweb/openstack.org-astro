import test from 'node:test';
import assert from 'node:assert/strict';
import {
  companyMembership,
  createCompanyMembershipLoader,
} from '../../src/lib/server/company-membership.mjs';
const company = {
  id: 5095,
  name: 'vMind',
  url: 'https://vmind.example/',
  logo: 'https://images.example/vmind.png',
  display_on_site: true,
};
function payload(companies = [company]) {
  return {
    id: 1,
    sponsorship_types: [1, 2, 3, 5, 43].map((id) => ({
      id,
      supporting_companies: id === 3 ? companies.map((company) => ({ company })) : [],
    })),
  };
}
test('new companies and tier moves appear without changing imported membership', () => {
  const data = payload();
  assert.equal(companyMembership(data).silver[0].id, 5095);
  assert.equal(companyMembership(data).silver[0].href, company.url);
  data.sponsorship_types[1].supporting_companies = data.sponsorship_types[2].supporting_companies;
  data.sponsorship_types[2].supporting_companies = [];
  const moved = companyMembership(data);
  assert.equal(moved.silver.length, 0);
  assert.equal(moved.gold[0].name, 'vMind');
});
test('legacy visibility flags do not hide members; duplicates and unsafe links stay guarded', () => {
  const data = payload([
    company,
    company,
    { ...company, id: 2, display_on_site: false },
    { ...company, id: 3, url: 'javascript:bad', logo: 'javascript:bad' },
  ]);
  const rows = companyMembership(data).silver;
  assert.equal(rows.length, 3);
  assert.equal(rows[1].id, 2);
  assert.equal(rows[2].href, 'https://openinfra.org/members/');
  assert.equal(rows[2].logo, '');
});
test('partial responses cannot replace a complete catalogue', () => {
  const data = payload();
  data.sponsorship_types.pop();
  assert.throws(() => companyMembership(data), /Incomplete/);
});
test('coalesces requests, refreshes membership and retains last good on outage', async () => {
  let time = 0,
    calls = 0,
    fail = false,
    companies = [company];
  const load = createCompanyMembershipLoader(
    async () => {
      calls++;
      if (fail) throw Error('outage');
      return Response.json(payload(companies));
    },
    () => time,
  );
  const [a, b] = await Promise.all([load(), load()]);
  assert.equal(a, b);
  assert.equal(calls, 1);
  await load();
  assert.equal(calls, 1);
  time = 300001;
  companies = [];
  assert.equal((await load()).silver.length, 0);
  time = 600002;
  fail = true;
  assert.equal((await load()).silver.length, 0);
  await load();
  assert.equal(calls, 3);
});
test('cold failure uses public snapshot including vMind', async () => {
  const load = createCompanyMembershipLoader(async () => new Response('', { status: 503 }));
  assert.ok((await load()).silver.some((c) => c.id === 5095));
});
