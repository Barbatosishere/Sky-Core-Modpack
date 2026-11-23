'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.resolve(__dirname,
  '../minecraft/kubejs/server_scripts/skypack/20_milestone_bridge.js'), 'utf8');
const contract = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../docs/pack/core-contract.json'), 'utf8'));
const taskIds = Object.fromEntries(contract.milestones.map(entry => [entry.name, entry.task_id]));
const entropyIds = Object.fromEntries(contract.entropy_evidence.map(entry => [entry.name, entry.task_id]));
const chapters = fs.readdirSync(path.join(__dirname, '../minecraft/config/ftbquests/quests/chapters'))
  .filter(name => name.endsWith('.snbt'))
  .map(name => JSON.parse(fs.readFileSync(path.join(__dirname, '../minecraft/config/ftbquests/quests/chapters', name), 'utf8')));
const authoredTasks = new Map(chapters.flatMap(chapter => chapter.quests.flatMap(quest =>
  quest.tasks.map(task => [task.id, {quest, chapter}]))));
const firstChapter = chapters.find(chapter => chapter.filename === '01_sky_and_tree');
const legacyChapterMilestones = JSON.parse(fs.readFileSync(path.join(__dirname,
  '../docs/pack/skycore-chapter-1.v1.json'), 'utf8')).milestones.map(m => m.id);
const TEAM_A = '00000000-0000-0000-0000-000000000001';
const TEAM_B = '00000000-0000-0000-0000-000000000002';

function harness(installed = true, entropyApi = true) {
  let tick = 0;
  const handlers = {};
  const errors = [];
  const players = [];
  const teams = new Map([[TEAM_A, new Set()], [TEAM_B, new Set()]]);
  const blocked = new Set();
  const pending = new Map();
  const parentIds = { quest: authoredTasks.get(taskIds.first_tree).quest.id, chapter: firstChapter.id };
  const parentClears = [];
  const validateId = id => {
    assert.equal(typeof id, 'string', '64-bit task IDs must not pass through JS numbers');
    assert.match(id, /^[0-7][0-9A-F]{15}$/);
  };
  const quests = {
    getObject(level, id) {
      assert.equal(typeof level, 'object', 'KubeJS exposes player.level as a property');
      validateId(id);
      const {quest, chapter} = authoredTasks.get(id);
      return { getQuest: () => ({
        toString: () => quest.id,
        taskId: id,
        // Actual FTB non-repeatable quests count an existing completion flag
        // as 100 even when their task progress has subsequently been reset.
        getRelativeProgressFromChildren: data => data.hasProgress(quest.id) || quest.tasks.every(t => data.hasProgress(t.id)) ? 100 : 0,
        allTasksCompleted: data => quest.tasks.every(t => data.hasProgress(t.id)),
        getChapter: () => ({
          toString: () => chapter.id,
          // FTB 2101.1.38 ignores optional quests for chapter progression.
          getRelativeProgressFromChildren: data => chapter.quests.filter(q => !q.optional)
            .every(q => data.hasProgress(q.id) || q.tasks.every(t => data.hasProgress(t.id))) ? 100 : 0
        })
      }) };
    },
    getServerDataFromPlayer(player) {
      const team = player.ftbTeam;
      const state = teams.get(team);
      return {
        getData: () => ({
          getTeamId: () => team,
          hasProgress: id => state.has(id),
          areDependenciesComplete: quest => !blocked.has(quest.taskId),
          setCompleted(id, date) {
            assert.equal(typeof id, 'bigint', 'Native long IDs must remain exact');
            assert.equal(date, null);
            const hex = id.toString(16).toUpperCase().padStart(16, '0');
            parentClears.push(hex);
            state.delete(hex);
          }
        }),
        isCompleted: id => { validateId(id); return state.has(id); },
        getTaskProgress: id => state.has(id) ? 1 : (pending.get(team + id) || 0),
        complete: id => {
          validateId(id);
          // FTB does not re-check completion when a nonzero value is unchanged.
          if (pending.has(team + id)) return;
          if (blocked.has(id)) pending.set(team + id, 1);
          else state.add(id);
        },
        reset: id => { validateId(id); state.delete(id); pending.delete(team + id); }
      };
    }
  };
  const server = {
    getTickCount: () => tick,
    getPlayerList: () => ({ getPlayers: () => players })
  };
  vm.runInNewContext(source, {
    Platform: { isLoaded: () => installed },
    Java: { loadClass(name) {
      assert.ok(installed, 'Missing core must not attempt class loading');
      if (name === 'dev.skycore.api.SkyCoreApi') {
        const api = { snapshotJson: p => p.raw };
        if (entropyApi) {
          api.entropyRuntimeReady = p => p.ready;
          api.entropySnapshotJson = p => {
            if (p.entropyError) throw new Error('QA read failure');
            return p.entropyRaw;
          };
        }
        return api;
      }
      if (name === 'java.lang.Long') return { valueOf(hex, radix) {
        assert.equal(radix, 16); validateId(hex); return BigInt('0x' + hex);
      } };
      if (name.endsWith('.FTBQuestsKubeJSWrapper')) return { INSTANCE: quests };
      throw new Error('Unexpected class: ' + name);
    } },
    ServerEvents: { tick: callback => { handlers.tick = callback; } },
    PlayerEvents: { loggedIn: callback => { handlers.login = callback; } },
    console: { warn() {}, error: message => errors.push(message) }
  }, { timeout: 10000 });
  return {
    handlers, errors, teams, blocked, pending, parentIds, parentClears,
    addPlayer() {
      const player = {
        raw: null, entropyRaw: null, ready: false, ftbTeam: TEAM_A, level: {},
        evidence(team, evidence, schema = 1) {
          this.ready = true;
          this.entropyRaw = JSON.stringify({ schema_version: schema, team_id: team, evidence });
        },
        snapshot(team, milestones, schema = 1) {
          this.ftbTeam = team;
          this.raw = JSON.stringify({ schema_version: schema, team_id: team, milestones });
        }
      };
      players.push(player);
      return player;
    },
    poll(nextTick) { tick = nextTick; handlers.tick({ server }); },
    login(player) { handlers.login({ player }); }
  };
}

test('without the core no handlers or API classes are registered', () => {
  assert.deepEqual(Object.keys(harness(false).handlers), []);
});

test('only core records complete the matching team custom tasks', () => {
  const h = harness();
  const a = h.addPlayer();
  const b = h.addPlayer();
  a.snapshot(TEAM_A, ['skycore:ch01/minerals_refined', 'skycore:ch01/first_tree']);
  b.snapshot(TEAM_B, []);
  h.poll(100);
  assert.ok(h.teams.get(TEAM_A).has(taskIds.world_fuel));
  assert.ok(h.teams.get(TEAM_A).has(taskIds.first_tree));
  assert.equal(h.teams.get(TEAM_A).size, 2);
  assert.equal(h.teams.get(TEAM_B).size, 0);
});

test('unready and malformed snapshots preserve progress; team changes do not inherit it', () => {
  const h = harness();
  const p = h.addPlayer();
  p.snapshot(TEAM_A, ['skycore:ch01/first_tree']);
  h.login(p);
  p.raw = null;
  h.poll(100);
  assert.ok(h.teams.get(TEAM_A).has(taskIds.first_tree));
  p.raw = '{invalid';
  h.poll(200);
  assert.ok(h.teams.get(TEAM_A).has(taskIds.first_tree));
  assert.equal(h.errors.length, 1);
  p.snapshot(TEAM_B, []);
  h.teams.set(TEAM_B, new Set(h.teams.get(TEAM_A)));
  h.poll(300);
  assert.equal(h.teams.get(TEAM_B).size, 0);
  assert.ok(h.teams.get(TEAM_A).has(taskIds.first_tree));
});

test('mismatched core and FTB identities never write either team', () => {
  const h = harness();
  const p = h.addPlayer();
  p.snapshot(TEAM_A, ['skycore:ch01/first_tree']);
  p.ftbTeam = TEAM_B;
  h.poll(100);
  assert.equal(h.teams.get(TEAM_A).size, 0);
  assert.equal(h.teams.get(TEAM_B).size, 0);
  p.ftbTeam = TEAM_A;
  h.poll(200);
  assert.ok(h.teams.get(TEAM_A).has(taskIds.first_tree));
});

test('every poll repairs copied FTB progress even when core state is unchanged', () => {
  const h = harness();
  const p = h.addPlayer();
  p.snapshot(TEAM_B, []);
  h.poll(100);
  h.teams.get(TEAM_B).add(taskIds.first_tree);
  h.poll(200);
  assert.equal(h.teams.get(TEAM_B).size, 0);
});

test('runtime storm and cognition IDs work; unknown or invented completion remains incomplete', () => {
  const h = harness();
  const p = h.addPlayer();
  p.snapshot(TEAM_A, ['skycore:ch03/storm_restored', 'skycore:ch05/cognition_substrate',
    'skypack:milestones/sky_civilization', 'skycore:invented/first_flight']);
  h.poll(100);
  assert.ok(h.teams.get(TEAM_A).has(taskIds.first_thunder));
  assert.ok(h.teams.get(TEAM_A).has(taskIds.cognitive_substrate));
  assert.ok(!h.teams.get(TEAM_A).has(taskIds.sky_civilization));
  assert.ok(!h.teams.get(TEAM_A).has(taskIds.first_flight));
});

test('all later chapter milestones synchronize only from authoritative team records and repair foreign copies', () => {
  const h = harness();
  const p = h.addPlayer();
  const later = contract.milestones.filter(m => !['world_fuel','first_tree'].includes(m.name));
  p.snapshot(TEAM_A, later.map(m=>m.source_core_milestone));
  h.poll(100);
  for (const m of later) assert.ok(h.teams.get(TEAM_A).has(m.task_id),m.name);
  p.snapshot(TEAM_B, []);
  for (const id of h.teams.get(TEAM_A)) h.teams.get(TEAM_B).add(id);
  h.poll(200);
  for (const m of later) {
    assert.ok(!h.teams.get(TEAM_B).has(m.task_id),m.name+' foreign record cleared');
    assert.ok(h.teams.get(TEAM_A).has(m.task_id),m.name+' original record retained');
  }
});

test('unsupported snapshot schema does not reset display; valid login reconciles it', () => {
  const h = harness();
  const p = h.addPlayer();
  h.teams.get(TEAM_B).add(taskIds.first_tree);
  p.snapshot(TEAM_B, [], 2);
  h.login(p);
  assert.ok(h.teams.get(TEAM_B).has(taskIds.first_tree));
  p.snapshot(TEAM_B, []);
  h.login(p);
  assert.equal(h.teams.get(TEAM_B).size, 0);
});

test('linear quest prerequisites delay submission and stale pending values are repaired', () => {
  const h = harness();
  const p = h.addPlayer();
  p.snapshot(TEAM_A, ['skycore:ch01/first_tree']);
  h.blocked.add(taskIds.first_tree);
  h.poll(100);
  assert.equal(h.teams.get(TEAM_A).size, 0);
  assert.equal(h.pending.size, 0, 'Blocked linear tasks must not be pre-filled');
  // A pending 1/1 value can predate a reload or come from an FTB merge.
  h.pending.set(TEAM_A + taskIds.first_tree, 1);
  h.blocked.clear();
  h.poll(200);
  assert.ok(h.teams.get(TEAM_A).has(taskIds.first_tree));
  assert.equal(h.pending.size, 0);
  assert.equal(h.teams.get(TEAM_B).size, 0);
});

test('foreign quest and chapter flags are cleared without resetting ordinary tasks', () => {
  const h = harness();
  const p = h.addPlayer();
  p.snapshot(TEAM_B, []);
  const ordinaryId = '7123456789ABCDDD';
  h.teams.get(TEAM_B).add(taskIds.first_tree);
  h.teams.get(TEAM_B).add(h.parentIds.quest);
  h.teams.get(TEAM_B).add(h.parentIds.chapter);
  h.teams.get(TEAM_B).add(ordinaryId);
  h.poll(100);
  assert.deepEqual([...h.teams.get(TEAM_B)], [ordinaryId]);
  assert.equal(h.teams.get(TEAM_A).size, 0);
});

test('old Java API keeps legacy synchronization and logs missing entropy methods once', () => {
  const h = harness(true, false);
  const p = h.addPlayer();
  p.snapshot(TEAM_A, ['skycore:ch01/minerals_refined']);
  h.teams.get(TEAM_A).add(entropyIds.entropy_world_fuel_supplied);
  h.poll(100);
  h.poll(200);
  assert.ok(h.teams.get(TEAM_A).has(taskIds.world_fuel));
  assert.ok(h.teams.get(TEAM_A).has(entropyIds.entropy_world_fuel_supplied));
  assert.equal(h.errors.length, 1);
});

test('legacy proxy and inventory cannot fabricate production or supply', () => {
  const h = harness();
  const p = h.addPlayer();
  p.snapshot(TEAM_A, ['skycore:ch01/minerals_refined', 'skycore:entropy/world_fuel_supplied']);
  p.inventory = ['skycore:world_fuel'];
  p.evidence(TEAM_A, []);
  h.poll(100);
  assert.deepEqual([...h.teams.get(TEAM_A)], [taskIds.world_fuel]);
});

test('production and supply are independent and only mirror matching team evidence', () => {
  const h = harness();
  const a = h.addPlayer();
  const b = h.addPlayer();
  a.snapshot(TEAM_A, ['skycore:ch01/minerals_refined']);
  b.snapshot(TEAM_B, []);
  a.evidence(TEAM_A, ['skycore:entropy/world_fuel_produced']);
  b.evidence(TEAM_B, ['skycore:entropy/world_fuel_supplied']);
  h.poll(100);
  assert.ok(h.teams.get(TEAM_A).has(entropyIds.entropy_world_fuel_produced));
  assert.ok(!h.teams.get(TEAM_A).has(entropyIds.entropy_world_fuel_supplied));
  assert.ok(h.teams.get(TEAM_B).has(entropyIds.entropy_world_fuel_supplied));
  assert.ok(!h.teams.get(TEAM_B).has(entropyIds.entropy_world_fuel_produced));
});

test('invalid, unavailable and failing entropy reads retain state while legacy keeps progressing', () => {
  const h = harness();
  const p = h.addPlayer();
  const id = entropyIds.entropy_world_fuel_supplied;
  h.teams.get(TEAM_A).add(id);
  const invalid = [null, '{invalid', JSON.stringify({schema_version: 2, team_id: TEAM_A, evidence: []}),
    JSON.stringify({schema_version: 1, team_id: TEAM_A, evidence: [42]}),
    JSON.stringify({schema_version: 1, team_id: 'bad', evidence: []})];
  p.ready = true;
  let tick = 0;
  for (const raw of invalid) {
    p.entropyRaw = raw;
    p.snapshot(TEAM_A, ['skycore:ch01/minerals_refined']);
    h.poll(tick += 100);
    assert.ok(h.teams.get(TEAM_A).has(id));
    assert.ok(h.teams.get(TEAM_A).has(taskIds.world_fuel));
  }
  p.entropyError = true;
  h.poll(tick += 100);
  assert.ok(h.teams.get(TEAM_A).has(id));
  p.entropyError = false;
  p.evidence(TEAM_A, []);
  p.ready = false;
  h.poll(tick += 100);
  assert.ok(h.teams.get(TEAM_A).has(id));
  p.ready = true;
  h.poll(tick += 100);
  assert.ok(!h.teams.get(TEAM_A).has(id));
});

test('legacy failures do not prevent valid independent entropy reads', () => {
  const h = harness();
  const p = h.addPlayer();
  p.raw = '{invalid';
  p.evidence(TEAM_A, ['skycore:entropy/world_fuel_supplied']);
  h.poll(100);
  assert.ok(h.teams.get(TEAM_A).has(entropyIds.entropy_world_fuel_supplied));
});

test('entropy UUID mismatch never mutates display; party changes repair foreign progress', () => {
  const h = harness();
  const p = h.addPlayer();
  p.snapshot(TEAM_B, []);
  p.evidence(TEAM_A, ['skycore:entropy/world_fuel_supplied']);
  h.teams.get(TEAM_B).add(entropyIds.entropy_world_fuel_produced);
  h.poll(100);
  assert.ok(h.teams.get(TEAM_B).has(entropyIds.entropy_world_fuel_produced));
  assert.ok(!h.teams.get(TEAM_B).has(entropyIds.entropy_world_fuel_supplied));
  p.evidence(TEAM_B, []);
  h.poll(200);
  assert.equal(h.teams.get(TEAM_B).size, 0);
});

test('entropy evidence survives blocked prerequisites and synchronizes on login/reload', () => {
  const h = harness();
  const p = h.addPlayer();
  const id = entropyIds.entropy_world_fuel_supplied;
  p.evidence(TEAM_A, ['skycore:entropy/world_fuel_supplied']);
  h.blocked.add(id);
  h.poll(100);
  assert.equal(h.pending.size, 0);
  assert.ok(!h.teams.get(TEAM_A).has(id));
  h.pending.set(TEAM_A + id, 1);
  h.blocked.clear();
  h.login(p);
  assert.ok(h.teams.get(TEAM_A).has(id));
  assert.equal(h.pending.size, 0);
  // A fresh script context has no cache; the persisted snapshot is sufficient.
  const reload = harness();
  const next = reload.addPlayer();
  next.evidence(TEAM_A, ['skycore:entropy/world_fuel_supplied']);
  reload.login(next);
  assert.ok(reload.teams.get(TEAM_A).has(id));
});

test('a same-team unready player cannot suppress a later ready member', () => {
  const h = harness();
  const a = h.addPlayer();
  const b = h.addPlayer();
  a.snapshot(TEAM_A, []);
  b.snapshot(TEAM_A, []);
  b.evidence(TEAM_A, ['skycore:entropy/world_fuel_produced']);
  h.poll(100);
  assert.ok(h.teams.get(TEAM_A).has(entropyIds.entropy_world_fuel_produced));
});

function completeLegacyChapter(h, player) {
  player.snapshot(TEAM_A, legacyChapterMilestones);
  const state = h.teams.get(TEAM_A);
  for (const quest of firstChapter.quests.filter(q => !q.optional)) {
    state.add(quest.id);
    for (const task of quest.tasks) state.add(task.id);
  }
  state.add(firstChapter.id);
  return [...state];
}

for (const evidence of [[], ['skycore:entropy/world_fuel_produced'], ['skycore:entropy/world_fuel_supplied']]) {
  test('legal chapter survives login, repeated polling and reload with optional evidence ' + JSON.stringify(evidence), () => {
    const h = harness();
    const p = h.addPlayer();
    const legacy = completeLegacyChapter(h, p);
    p.evidence(TEAM_A, evidence);
    const check = fixture => {
      for (const id of legacy) assert.ok(fixture.teams.get(TEAM_A).has(id), 'Lost legal legacy progress: ' + id);
      assert.ok(!fixture.parentClears.includes(firstChapter.id), 'Legal chapter timestamp was cleared');
      assert.deepEqual(fixture.errors, []);
    };
    h.login(p);
    check(h);
    for (const tick of [100, 200, 500]) { h.poll(tick); check(h); }
    const reload = harness();
    reload.teams.set(TEAM_A, new Set(h.teams.get(TEAM_A)));
    const next = reload.addPlayer();
    next.snapshot(TEAM_A, legacyChapterMilestones);
    next.evidence(TEAM_A, evidence);
    reload.login(next);
    reload.poll(100);
    reload.poll(200);
    check(reload);
  });
}

for (const withTaskProgress of [false, true]) {
  test('false optional parent is repaired without clearing a legal chapter; task progress=' + withTaskProgress, () => {
    const h = harness();
    const p = h.addPlayer();
    const legacy = completeLegacyChapter(h, p);
    p.evidence(TEAM_A, []);
    const id = entropyIds.entropy_world_fuel_supplied;
    const questId = authoredTasks.get(id).quest.id;
    const state = h.teams.get(TEAM_A);
    state.add(questId);
    if (withTaskProgress) state.add(id);
    h.login(p);
    h.poll(100);
    assert.ok(!state.has(id));
    assert.ok(!state.has(questId), 'Stale optional quest flag must still be removed');
    for (const old of legacy) assert.ok(state.has(old), 'Lost legal legacy progress: ' + old);
    assert.ok(!h.parentClears.includes(firstChapter.id));
    assert.deepEqual(h.errors, []);
  });
}
