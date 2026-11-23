'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync} = require('node:child_process');
const root = path.resolve(__dirname, '..');
const spec = JSON.parse(fs.readFileSync(path.join(root, 'docs/pack/journey-content.json'), 'utf8'));
function recipes(flags) {
  return JSON.parse(execFileSync(process.execPath, [path.join(__dirname, 'check_recipes.cjs'), ...flags], {encoding:'utf8'}));
}
const full = ['--core','--entropy','--world-fuel','--journey'];
test('journey definitions register exactly with all runtime items and retain their gates', () => {
  const data = recipes(full);
  const byId = new Map(data.recipes.map(r=>[r.id,r.recipe]));
  for (const record of spec.recipes) assert.deepEqual(byId.get(record.id),record.json);
  assert.equal(byId.get('skypack:journey/crop_foundation').required_milestone,'skycore:ch04/ecosystem_created');
  assert.equal(byId.get('skypack:journey/trade_emeralds').required_milestone,'skycore:ch05/first_villager');
  assert.ok(!data.recipes.some(r=>r.recipe.result?.id==='skycore:cognitive_substrate'));
});
test('old cores or one missing runtime item deactivate the entire journey recipe group', () => {
  for (const flags of [[],full.slice(0,2),full.slice(0,3),[...full,'--missing-item=skycore:world_restorer']]) {
    const ids = new Set(recipes(flags).recipes.map(r=>r.id));
    for (const record of spec.recipes) assert.ok(!ids.has(record.id));
  }
});
test('charged and ordinary certus sieve shortcuts are both removed for every mesh', () => {
  const removed = new Set(recipes(full).removals.map(r=>r.id));
  for (const type of ['sieve','compressed_sieve']) for (const mesh of ['string','flint','iron','golden','diamond','netherite'])
    for (const item of ['certus_quartz_crystal','charged_certus_quartz_crystal'])
      assert.ok(removed.has(`exdeorum:${type}/sand/${mesh}/${item}`));
});
test('all authored milestones have a distinct authoritative runtime ID', () => {
  const map = JSON.parse(fs.readFileSync(path.join(root,'docs/pack/milestone-mapping.json'),'utf8')).mapping;
  const values = Object.values(map);
  assert.ok(values.every(v=>typeof v==='string'&&v.startsWith('skycore:')));
  assert.equal(new Set(values).size,values.length);
});
