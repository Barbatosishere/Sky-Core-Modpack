ServerEvents.generateData('last', function (event) {
  event.json('create_better_motors:loot_table/blocks/reggarfoniteblock.json', {
    'neoforge:conditions': [{ type: 'neoforge:item_exists', item: 'create_better_motors:reggarfoniteblock' }],
    type: 'minecraft:block',
    pools: [{
      bonus_rolls: 0,
      conditions: [{ condition: 'minecraft:survives_explosion' }],
      entries: [{ type: 'minecraft:item', name: 'create_better_motors:reggarfoniteblock' }],
      rolls: 1
    }],
    random_sequence: 'create_better_motors:blocks/reggarfoniteblock'
  });
  event.json('c:tags/item/raw_materials/reggarfonite.json', {
    replace: true,
    values: [
      { id: 'create_better_motors:raw_reggarfonite', required: false },
      { id: 'create_better_motors:crushed_raw_reggarfonite', required: false }
    ]
  });
});
