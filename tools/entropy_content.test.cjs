'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { execFileSync } = require('node:child_process');
const root = path.resolve(__dirname, '..');
const contract = JSON.parse(fs.readFileSync(path.join(root, 'docs/pack/skycore-entropy-shelter.v1.json'), 'utf8'));
const ids = contract.registry.items_only.concat(contract.registry.blocks_with_same_id_items);
const recipeScript = fs.readFileSync(path.join(root, 'minecraft/kubejs/server_scripts/skypack/01_entropy_shelter.js'), 'utf8');
const infoScript = fs.readFileSync(path.join(root, 'minecraft/kubejs/client_scripts/10_entropy_information.js'), 'utf8');

function recipes(args) {
  return JSON.parse(execFileSync(process.execPath, [path.join(__dirname, 'check_recipes.cjs'), ...args], {encoding: 'utf8'})).recipes;
}

test('absent and legacy core emit no entropy recipes; new core emits exactly the paired contract recipes', () => {
  for (const args of [[], ['--core']]) {
    assert.equal(recipes(args).filter(r => r.id.startsWith('skycore:entropy/')).length, 0);
  }
  const actual = recipes(['--core', '--entropy']).filter(r => r.id.startsWith('skycore:entropy/'));
  assert.deepEqual(actual, contract.recipes.recipe_examples.map(r => ({id: r.id, recipe: r.json})));
  const fuel = actual.find(r => r.id === 'skycore:entropy/world_fuel').recipe;
  assert.deepEqual(fuel.results, [{id: 'skycore:world_fuel', count: 1}, {id: 'skycore:anti_entropy_stone', count: 1}]);
});

test('any missing entropy registration prevents partial recipe publication', () => {
  for (const id of ids) {
    assert.equal(recipes(['--core', '--entropy', '--missing-item=' + id]).filter(r => r.id.startsWith('skycore:entropy/')).length, 0);
  }
});

test('absent core never resolves item registry during recipe callback', () => {
  vm.runInNewContext(recipeScript, {
    ServerEvents: { recipes(fn) { fn({custom() { assert.fail('Unexpected recipe'); }}); } },
    Platform: { isLoaded() { return false; } }
  });
});

test('JEI information adds only existing items and remains inert without core', () => {
  const expected = JSON.parse(fs.readFileSync(path.join(root, 'docs/pack/entropy-information.json'), 'utf8'));
  for (const installed of [false, true]) {
    for (const existing of [[], ids, Object.keys(expected)]) {
      const added = {};
      vm.runInNewContext(infoScript, {
        RecipeViewerEvents: { addInformation(type, fn) {
          assert.equal(type, 'item');
          fn({add(id, lines) { assert.ok(existing.includes(id)); added[id] = JSON.parse(JSON.stringify(lines)); }});
        } },
        Platform: { isLoaded() { return installed; } },
        Item: { exists(id) { assert.ok(installed); return existing.includes(id); } }
      });
      assert.deepEqual(added, Object.fromEntries(Object.entries(expected).filter(([id]) => installed && existing.includes(id))));
    }
  }
});
