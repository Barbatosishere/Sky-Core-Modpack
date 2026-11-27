'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.resolve(__dirname, '..');

function register(core, create, missing) {
  const recipes = [];
  vm.runInNewContext(fs.readFileSync(path.join(root, 'minecraft/kubejs/server_scripts/skypack/02_world_fuel_cycle.js'), 'utf8'), {
    ServerEvents: {recipes(callback) {callback({custom(recipe) {return {id(id) {recipes.push({id, recipe: JSON.parse(JSON.stringify(recipe))});}};}});}},
    Platform: {isLoaded(id) {return id === 'skycore' ? core : id === 'create' && create;}},
    Item: {exists(id) {assert.ok(core); return id !== missing;}}
  });
  return recipes;
}

test('fuel recipes remain inactive with absent or outdated core registrations', () => {
  assert.deepEqual(register(false, true), []);
  assert.deepEqual(register(true, true, 'skycore:world_fuel_synthesizer'), []);
  assert.deepEqual(register(true, true, 'skycore:anti_entropy_stone'), []);
});

test('without Create retain vanilla recipes and skip mixing', () => {
  const recipes = register(true, false);
  assert.deepEqual(recipes.slice(0, 2).map(record => record.id), ['skypack:world_fuel/collector', 'skypack:world_fuel/powder']);
  const stonecutting = recipes.slice(2);
  const colors = ['white', 'orange', 'magenta', 'light_blue', 'yellow', 'lime', 'pink', 'gray',
    'light_gray', 'cyan', 'purple', 'blue', 'brown', 'green', 'red', 'black'];
  const fullStacks = [...colors.map(color => `${color}_concrete`), 'stone_bricks', 'smooth_stone'];
  const lights = ['ochre_froglight', 'verdant_froglight', 'pearlescent_froglight'];
  assert.deepEqual(stonecutting.map(({recipe}) => recipe.result).sort((left, right) => left.id.localeCompare(right.id)), [
    ...fullStacks.map(block => ({id: `minecraft:${block}`, count: 64})),
    ...lights.map(block => ({id: `minecraft:${block}`, count: 16}))
  ].sort((left, right) => left.id.localeCompare(right.id)));
  for (const {recipe} of stonecutting) {
    assert.equal(recipe.type, 'minecraft:stonecutting');
    assert.deepEqual(recipe.ingredient, {item: 'skycore:anti_entropy_stone'});
  }
});

test('residue washing uses one residue and exactly 100 mB water with no bucket shortcut', () => {
  const recipes = register(true, true);
  const washing = recipes.find(record => record.id === 'skypack:world_fuel/wash_residue').recipe;
  assert.equal(washing.type, 'create:mixing');
  assert.deepEqual(washing.ingredients, [{item: 'skycore:transmutation_residue'}, {type: 'neoforge:single', fluid: 'minecraft:water', amount: 100}]);
  assert.deepEqual(washing.results, [{id: 'skycore:transmutation_powder', count: 1}]);
  assert.equal(washing.processing_time, 30);
  assert.equal(washing.heat_requirement, undefined);
  assert.ok(recipes.every(record => JSON.stringify(record.recipe).indexOf('water_bucket') === -1));
});
