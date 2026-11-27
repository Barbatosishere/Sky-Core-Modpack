import dev.latvian.mods.rhino.ContextFactory;
import dev.latvian.mods.rhino.Parser;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

/** Parse pack scripts with the actual installed Rhino version, without starting a world. */
class CheckRhinoSyntax {
    public static void main(String[] args) throws Exception {
        if (args.length == 0) throw new IllegalArgumentException("Pass at least one script path");
        var context = new ContextFactory().enter();
        for (String argument : args) {
            var file = Path.of(argument);
            new Parser(context).parse(Files.readString(file, StandardCharsets.UTF_8), file.toString(), 1);
            System.out.println("Rhino syntax parsed: " + file);
        }
    }
}
