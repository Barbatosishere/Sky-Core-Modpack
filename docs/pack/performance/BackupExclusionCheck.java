import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.TreeMap;
import java.util.zip.ZipFile;
import net.creeperhost.ftbbackups.config.Config;
import net.creeperhost.ftbbackups.config.ConfigData;
import net.creeperhost.ftbbackups.repack.blue.endless.jankson.Jankson;
import net.creeperhost.ftbbackups.utils.FileUtils;

public class BackupExclusionCheck {
    public static void main(String[] arguments) throws Exception {
        var parser = Jankson.builder().build();
        var baseline = parser.fromJson(parser.load(Path.of(arguments[0]).toFile()), ConfigData.class);
        var candidate = parser.fromJson(parser.load(Path.of(arguments[1]).toFile()), ConfigData.class);
        require(baseline.excluded.isEmpty(), "Unexpected baseline exclusions");
        require(candidate.excluded.equals(List.of("*.neoforge-tmp")), "Unexpected candidate exclusions");
        for (var field : ConfigData.class.getFields()) {
            if (!field.getName().equals("excluded")) {
                require(field.get(baseline).equals(field.get(candidate)), "Changed field " + field.getName());
            }
        }
        var temporaryFiles = List.of(
            "world/dimensions/skycore/team/29/sky/data/enderio_conduit_network.dat8627212977907877020.neoforge-tmp",
            "world/dimensions/anvilcraft/overworld_like/data/an_redstone_signals.dat16405880455784921156.neoforge-tmp"
        );
        var permanentFiles = new LinkedHashMap<String, String>();
        permanentFiles.put("world/level.dat", "level data");
        permanentFiles.put("world/level.dat_old", "previous level data");
        permanentFiles.put("world/playerdata/6771e4b5-2b06-3e77-9b72-d1154676d8f1.dat", "QA player");
        permanentFiles.put("world/dimensions/skycore/team/29/sky/data/enderio_conduit_network.dat", "conduit data");
        permanentFiles.put("world/dimensions/anvilcraft/overworld_like/data/an_redstone_signals.dat", "signal data");
        permanentFiles.put("world/ftbquests/team.snbt", "quest data");
        permanentFiles.put("world/data/retained.tmp", "other temporary suffix");
        permanentFiles.put("world/data/retained.neoforge-tmp.keep", "different suffix");
        for (var name : temporaryFiles) {
            require(FileUtils.matchesAny(Path.of(name), candidate.excluded), "Temporary path retained " + name);
        }
        for (var name : permanentFiles.keySet()) {
            require(!FileUtils.matchesAny(Path.of(name), candidate.excluded), "Permanent path excluded " + name);
        }
        var output = Path.of(arguments[2]);
        Files.createDirectories(output);
        var fixture = output.resolve("fixture");
        var allFiles = new LinkedHashMap<>(permanentFiles);
        for (var name : temporaryFiles) {
            allFiles.put(name, "transient bytes");
        }
        allFiles.put("world/session.lock", "lock bytes");
        for (var entry : allFiles.entrySet()) {
            var target = fixture.resolve(entry.getKey());
            Files.createDirectories(target.getParent());
            Files.writeString(target, entry.getValue(), StandardCharsets.UTF_8);
        }
        var baselineExpected = new LinkedHashMap<>(allFiles);
        baselineExpected.remove("world/session.lock");
        for (int round = 1; round <= 3; round++) {
            Config.update(baseline);
            var baselineZip = output.resolve("baseline-" + round + ".zip");
            FileUtils.zip(baselineZip, fixture, List.of(fixture.resolve("world")));
            checkArchive(baselineZip, baselineExpected);
            Config.update(candidate);
            var candidateZip = output.resolve("candidate-" + round + ".zip");
            FileUtils.zip(candidateZip, fixture, List.of(fixture.resolve("world")));
            checkArchive(candidateZip, permanentFiles);
        }
        System.out.println("{\"passed\":true,\"config_changed_fields\":[\"excluded\"],"
            + "\"path_cases\":10,\"zip_pairs\":3,\"retained_entries_per_candidate\":8,"
            + "\"excluded_transient_entries_per_candidate\":2,\"full_game_runs\":0}");
    }

    private static void checkArchive(Path archive, Map<String, String> expected) throws Exception {
        var actual = new TreeMap<String, String>();
        try (var zip = new ZipFile(archive.toFile())) {
            var entries = zip.entries();
            while (entries.hasMoreElements()) {
                var entry = entries.nextElement();
                try (var stream = zip.getInputStream(entry)) {
                    actual.put(entry.getName().replace('\\', '/'),
                        new String(stream.readAllBytes(), StandardCharsets.UTF_8));
                }
            }
        }
        require(actual.equals(expected), "ZIP content mismatch " + archive);
    }

    private static void require(boolean condition, String message) {
        if (!condition) {
            throw new IllegalStateException(message);
        }
    }
}
