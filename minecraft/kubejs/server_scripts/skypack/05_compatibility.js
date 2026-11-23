// BBLCompat 5.6.8 wraps a single tag in an intersection ingredient. Mekanism
// 10.7.19's incomplete-recipe scanner cannot inspect that custom ingredient.
// A single-child intersection equals its child: preserve the IDs and yields.
ServerEvents.generateData('last', function (event) {
  if (!Platform.isLoaded('bblcompat')) return;
  var colors = ['white', 'orange', 'magenta', 'light_blue', 'yellow', 'lime', 'pink', 'gray',
    'light_gray', 'cyan', 'purple', 'blue', 'brown', 'green', 'red', 'black'];
  colors.forEach(function (color) {
    var tag = 'bblcore:tintable/' + color;
    event.json('bblcompat:recipe/mekanism/pigment_extracting/color_tags/' + color + '.json', {
      type: 'mekanism:pigment_extracting',
      'neoforge:conditions': [
        { type: 'neoforge:mod_loaded', modid: 'mekanism' },
        { type: 'neoforge:mod_loaded', modid: 'bblcore' },
        { type: 'neoforge:not', value: { type: 'neoforge:tag_empty', tag: tag } }
      ],
      input: { tag: tag, count: 1 },
      output: { amount: 64, id: 'mekanism:' + color }
    });
  });
});
