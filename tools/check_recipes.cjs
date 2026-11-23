'use strict';

// Evaluate the actual recipe registration callback without starting Minecraft.
// This validates emitted data; it does not claim to simulate native machines.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const recipes = [];
const removals = [];
const recipeOverrides = [];
const event = {
  custom(recipe) {
    return { id(id) { recipes.push({ id, recipe }); return this; } };
  },
  remove(filter) { removals.push(filter); }
};
const includeCore = process.argv.includes('--core');
const includeEntropy = includeCore && process.argv.includes('--entropy');
const includeWorldFuel = includeEntropy && process.argv.includes('--world-fuel');
const includeJourney = includeWorldFuel && process.argv.includes('--journey');
const missingItem = process.argv.find(arg => arg.startsWith('--missing-item='));
const directory = path.resolve(__dirname, '../minecraft/kubejs/server_scripts/skypack');
const scripts = fs.readdirSync(directory).filter(name => name.endsWith('.js') && /ServerEvents\.(recipes|generateData)\(/.test(fs.readFileSync(path.join(directory, name), 'utf8'))).sort();
const worldFuel = new Set(Object.keys(JSON.parse(fs.readFileSync(path.join(rootDirectory(), 'docs/pack/world-fuel-cycle.json'), 'utf8')).information));
const journeyPath = path.join(rootDirectory(), 'docs/pack/journey-content.json');
const journey = new Set(fs.existsSync(journeyPath) ? JSON.parse(fs.readFileSync(journeyPath, 'utf8')).registry : []);
function rootDirectory() { return path.resolve(__dirname, '..'); }
for (const name of scripts) {
  const script = path.resolve(__dirname, '../minecraft/kubejs/server_scripts/skypack', name);
  vm.runInNewContext(fs.readFileSync(script, 'utf8'), {
    ServerEvents: {
      recipes(callback) { callback(event); },
      generateData(stage, callback) {
        callback({ json(resource, recipe) {
          const match = /^([^:]+):recipe\/(.+)\.json$/.exec(resource);
          if (match) recipeOverrides.push({ id: `${match[1]}:${match[2]}`, recipe, stage });
        } });
      }
    },
    Platform: { isLoaded(id) { return id === 'skycore' ? includeCore : ['bblcompat', 'bblcore', 'mekanism', 'create'].includes(id); } },
    Item: { exists(id) {
      if (missingItem && id === missingItem.slice('--missing-item='.length)) return false;
      if (journey.has(id)) return includeJourney;
      if (worldFuel.has(id)) return includeWorldFuel;
      return includeEntropy;
    } },
    console: { info() {}, warn() {} }
  }, { filename: script, timeout: 10000 });
}
process.stdout.write(JSON.stringify({ recipes, removals, recipeOverrides }));
