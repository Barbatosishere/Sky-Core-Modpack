// Minecraft 1.21.1 / Create 6.0.10. Core world rules are owned by Sky Core.
ServerEvents.recipes(function (event) {
  function shaped(id, output, count, pattern, key) {
    var ingredients = {};
    Object.keys(key).forEach(function (symbol) {
      ingredients[symbol] = { item: key[symbol] };
    });
    event.custom({
      type: 'minecraft:crafting_shaped',
      category: 'misc',
      pattern: pattern,
      key: ingredients,
      result: { id: output, count: count }
    }).id('skypack:' + id);
  }

  function shapeless(id, output, count, inputs) {
    event.custom({
      type: 'minecraft:crafting_shapeless',
      category: 'misc',
      ingredients: inputs.map(function (item) { return { item: item }; }),
      result: { id: output, count: count }
    }).id('skypack:' + id);
  }

  function processing(id, type, ingredients, results, ticks) {
    var recipe = {
      type: 'create:' + type,
      ingredients: ingredients.map(function (item) { return typeof item === 'string' ? { item: item } : item; }),
      results: results
    };
    if (ticks !== undefined) recipe.processing_time = ticks;
    event.custom(recipe).id('skypack:' + id);
  }

  // Bootstrap metals are available before the first kinetic machine.
  // The first quartz and redstone are produced by the core's stone-age chain.
  shapeless('mineral/raw_iron', 'minecraft:raw_iron', 1,
    ['minecraft:granite', 'minecraft:granite', 'minecraft:quartz', 'minecraft:redstone']);
  shapeless('mineral/raw_copper', 'minecraft:raw_copper', 1,
    ['minecraft:diorite', 'minecraft:diorite', 'minecraft:quartz', 'minecraft:redstone']);
  shapeless('mineral/raw_zinc', 'create:raw_zinc', 1,
    ['minecraft:andesite', 'minecraft:andesite', 'minecraft:quartz', 'minecraft:redstone']);

  // Replace entry recipes while retaining the existing storage-block cycle.
  [
    'create:crafting/materials/andesite_alloy',
    'create:crafting/materials/andesite_alloy_from_zinc',
    'create:mixing/andesite_alloy',
    'create:mixing/andesite_alloy_from_zinc'
  ].forEach(function (id) { event.remove({ id: id }); });
  shapeless('mechanical/andesite_alloy', 'create:andesite_alloy', 2,
    ['minecraft:andesite', 'minecraft:andesite', 'minecraft:iron_ingot', 'minecraft:quartz']);
  processing('mechanical/andesite_alloy_mixing', 'mixing',
    ['minecraft:andesite', 'minecraft:andesite', 'minecraft:iron_ingot', 'minecraft:quartz'],
    [{ id: 'create:andesite_alloy', count: 4 }]);

  // Milling provides a useful upgrade before the crushing-wheel multiblock.
  ['minecraft:granite', 'minecraft:diorite', 'minecraft:andesite',
   'ae2:certus_quartz_crystal'].forEach(function (item) {
    event.remove({ type: 'create:milling', input: item });
  });
  event.remove({ type: 'create:pressing', input: 'minecraft:quartz' });
  event.remove({ type: 'create:pressing', input: 'ae2:certus_quartz_crystal' });
  processing('mineral/granite_milling', 'milling', ['minecraft:granite'],
    [{ id: 'minecraft:raw_iron' }, { id: 'minecraft:gold_nugget', chance: 0.5 }], 200);
  processing('mineral/diorite_milling', 'milling', ['minecraft:diorite'],
    [{ id: 'minecraft:raw_copper' }, { id: 'minecraft:quartz', chance: 0.5 }], 200);
  processing('mineral/andesite_milling', 'milling', ['minecraft:andesite'],
    [{ id: 'create:raw_zinc' }, { id: 'minecraft:redstone', chance: 0.25 }], 200);
  // First belts and paper cannot wait for kelp or sugar cane from the ecosystem.
  event.remove({ type: 'create:milling', input: 'minecraft:oak_leaves' });
  processing('mechanical/leaf_fiber', 'milling', ['minecraft:oak_leaves'],
    [{ id: 'minecraft:string', count: 2 }], 150);
  shaped('mechanical/fiber_belt', 'create:belt_connector', 1,
    ['SSS', 'SSS'], { S: 'minecraft:string' });
  processing('mechanical/leaf_paper', 'mixing',
    ['minecraft:oak_leaves', 'minecraft:oak_leaves',
     { type: 'neoforge:single', fluid: 'minecraft:water', amount: 100 }],
    [{ id: 'minecraft:paper', count: 2 }]);
  processing('mineral/amethyst_pressing', 'pressing', ['minecraft:quartz'],
    [{ id: 'minecraft:amethyst_shard' }]);
  processing('mineral/diamond_compacting', 'compacting',
    ['minecraft:charcoal', 'minecraft:charcoal', 'minecraft:charcoal',
     'minecraft:charcoal', 'minecraft:charcoal', 'minecraft:charcoal',
     'minecraft:charcoal', 'minecraft:charcoal', 'minecraft:quartz'],
    [{ id: 'minecraft:diamond' }]);
  shapeless('mineral/synthetic_netherrack', 'minecraft:netherrack', 4,
    ['minecraft:diorite', 'minecraft:quartz', 'minecraft:redstone', 'minecraft:charcoal']);

  // AE starts from mechanical crystals and fuel power, before Mekanism.
  ['string', 'flint', 'iron', 'golden', 'diamond', 'netherite'].forEach(function (mesh) {
    ['sieve', 'compressed_sieve'].forEach(function (sieve) {
      event.remove({ id: 'exdeorum:' + sieve + '/sand/' + mesh + '/certus_quartz_crystal' });
      event.remove({ id: 'exdeorum:' + sieve + '/sand/' + mesh + '/charged_certus_quartz_crystal' });
    });
  });
  processing('ae/certus_compacting', 'compacting',
    ['minecraft:quartz', 'minecraft:quartz', 'minecraft:redstone'],
    [{ id: 'ae2:certus_quartz_crystal', count: 2 }]);
  processing('ae/certus_pressing', 'pressing', ['ae2:certus_quartz_crystal'],
    [{ id: 'ae2:charged_certus_quartz_crystal' }]);
  processing('ae/certus_milling', 'milling', ['ae2:certus_quartz_crystal'],
    [{ id: 'ae2:certus_quartz_dust' }], 150);
  shaped('ae/logic_press', 'ae2:logic_processor_press', 1,
    ['IRI', 'GQG', 'III'],
    { I: 'create:iron_sheet', R: 'minecraft:redstone', G: 'minecraft:gold_nugget', Q: 'minecraft:quartz' });
  shaped('ae/calculation_press', 'ae2:calculation_processor_press', 1,
    ['IRI', 'GQG', 'III'],
    { I: 'create:iron_sheet', R: 'minecraft:redstone', G: 'minecraft:gold_nugget', Q: 'ae2:certus_quartz_crystal' });
  shaped('ae/engineering_press', 'ae2:engineering_processor_press', 1,
    ['IRI', 'GQG', 'III'],
    { I: 'create:iron_sheet', R: 'minecraft:redstone', G: 'minecraft:gold_nugget', Q: 'minecraft:diamond' });
  shaped('ae/silicon_press', 'ae2:silicon_press', 1,
    ['IRI', 'GQG', 'III'],
    { I: 'create:iron_sheet', R: 'minecraft:redstone', G: 'minecraft:gold_nugget', Q: 'ae2:silicon' });
  event.remove({ output: 'ae2:inscriber' });
  shaped('ae/mechanical_inscriber', 'ae2:inscriber', 1,
    ['IPI', 'CQI', 'IPI'],
    { I: 'create:iron_sheet', P: 'create:mechanical_press', C: 'create:andesite_casing', Q: 'minecraft:quartz' });

  // Full AE crafting becomes available with the electrical industry.
  event.remove({ output: 'ae2:crafting_unit' });
  shaped('ae/electrical_crafting_unit', 'ae2:crafting_unit', 1,
    ['ICI', 'BLB', 'IRI'],
    { I: 'minecraft:iron_ingot', C: 'ae2:calculation_processor', B: 'ae2:fluix_glass_cable',
      L: 'ae2:logic_processor', R: 'mekanism:basic_control_circuit' });

  // The first chamber cannot depend on archwood which needs source materials.
  event.remove({ output: 'ars_nouveau:imbuement_chamber' });
  shaped('magic/first_imbuement_chamber', 'ars_nouveau:imbuement_chamber', 1,
    ['GQG', 'C C', 'GQG'],
    { G: 'minecraft:gold_ingot', Q: 'minecraft:amethyst_shard', C: 'create:andesite_casing' });
  processing('magic/first_archwood', 'mixing',
    ['minecraft:oak_sapling', 'minecraft:amethyst_shard', 'ars_nouveau:source_gem'],
    [{ id: 'ars_nouveau:blue_archwood_sapling' }]);
  shapeless('magic/first_book', 'minecraft:book', 1,
    ['minecraft:paper', 'minecraft:paper', 'minecraft:paper', 'minecraft:string', 'ars_nouveau:source_gem']);
  // Native air/water essence pedestals require animals, snow or kelp from later chapters.
  processing('magic/air_essence', 'mixing',
    ['ars_nouveau:source_gem', 'ae2:charged_certus_quartz_crystal', 'minecraft:string'],
    [{ id: 'ars_nouveau:air_essence', count: 2 }]);
  processing('magic/earth_essence', 'mixing',
    ['ars_nouveau:source_gem', 'minecraft:andesite', 'minecraft:granite', 'minecraft:diorite'],
    [{ id: 'ars_nouveau:earth_essence', count: 2 }]);
  processing('magic/fire_essence', 'mixing',
    ['ars_nouveau:source_gem', 'minecraft:charcoal', 'minecraft:netherrack'],
    [{ id: 'ars_nouveau:fire_essence', count: 2 }]);
  processing('magic/water_essence', 'mixing',
    ['ars_nouveau:source_gem', { type: 'neoforge:single', fluid: 'minecraft:water', amount: 250 }],
    [{ id: 'ars_nouveau:water_essence', count: 2 }]);

  // Moss links restored climate to the first osmium and electrical machines.
  shapeless('wetware/raw_osmium', 'mekanism:raw_osmium', 1,
    ['minecraft:moss_block', 'minecraft:raw_iron', 'ars_nouveau:source_gem', 'minecraft:redstone']);
  event.remove({ output: 'mekanism:metallurgic_infuser' });
  shaped('wetware/metallurgic_infuser', 'mekanism:metallurgic_infuser', 1,
    ['IMI', 'SFS', 'ICI'],
    { I: 'minecraft:iron_ingot', M: 'minecraft:moss_block', S: 'ars_nouveau:source_gem',
      F: 'minecraft:furnace', C: 'create:precision_mechanism' });

  event.remove({ output: 'mysticalagriculture:inferium_seeds' });
  shaped('agriculture/inferium_seeds', 'mysticalagriculture:inferium_seeds', 1,
    ['EAE', 'MSM', 'EWE'],
    { E: 'mysticalagriculture:inferium_essence', A: 'mekanism:alloy_infused',
      M: 'minecraft:moss_block', S: 'ars_nouveau:source_gem', W: 'minecraft:wheat_seeds' });
  event.remove({ output: 'mysticalagriculture:prosperity_seed_base' });
  shaped('agriculture/prosperity_seed_base', 'mysticalagriculture:prosperity_seed_base', 1,
    [' P ', 'PWP', ' A '],
    { P: 'mysticalagriculture:prosperity_shard', W: 'minecraft:wheat_seeds', A: 'mekanism:alloy_infused' });
  shapeless('agriculture/first_sourceberry', 'ars_nouveau:sourceberry_bush', 2,
    ['ars_nouveau:blue_archwood_sapling', 'mekanism:bio_fuel', 'ars_nouveau:source_gem', 'minecraft:moss_block']);

  event.remove({ output: 'occultism:golden_sacrificial_bowl' });
  shaped('wisdom/golden_sacrificial_bowl', 'occultism:golden_sacrificial_bowl', 1,
    ['GCG', 'GBG', ' S '],
    { G: 'minecraft:gold_ingot', C: 'mekanism:elite_control_circuit',
      B: 'occultism:sacrificial_bowl', S: 'ars_nouveau:source_gem' });

  console.info('[skypack] Mechanical, AE, wetware and soul progression recipes loaded.');
});
