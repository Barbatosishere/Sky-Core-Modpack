(function () {
  var Util = Java.loadClass('net.minecraft.Util');
  var warmupNanos = 120000000000;
  var sampleNanos = 300000000000;
  var batchSize = 100;
  var active = null;

  ServerEvents.commandRegistry(function (event) {
    event.register(event.commands.literal('perfticks')
      .requires(function (source) { return source.hasPermission(4); })
      .executes(function () {
        if (active !== null) return 0;
        active = {start: Number(Util.getNanos()), rows: []};
        console.info('PERF_START ' + active.start);
        return 1;
      }));
  });

  ServerEvents.tick(function (event) {
    if (active === null) return;
    var offset = Number(Util.getNanos()) - active.start - warmupNanos;
    if (offset < 0) return;
    if (offset < sampleNanos) {
      var completedTick = event.server.getTickCount() - 1;
      var ring = event.server.getTickTimesNanos();
      if (completedTick > 0) {
        active.rows.push([completedTick, offset, Number(ring[completedTick % ring.length])]);
      }
      return;
    }

    var rows = active.rows;
    var window = {
      warmupStartNs: active.start,
      sampleStartNs: active.start + warmupNanos,
      sampleEndNs: active.start + warmupNanos + sampleNanos,
      observedEndOffsetNs: offset,
      firstTick: rows.length ? rows[0][0] : null,
      lastTick: rows.length ? rows[rows.length - 1][0] : null,
      count: rows.length
    };
    active = null;
    for (var index = 0; index < rows.length; index += batchSize) {
      console.info('PERF_TICKS ' + JSON.stringify(rows.slice(index, index + batchSize)));
    }
    console.info('PERF_WINDOW ' + JSON.stringify(window));
  });
})();
