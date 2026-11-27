"""Compile an external QA mod against the selected production core; never build/edit Sky Core."""
from __future__ import annotations
import argparse, hashlib, json, shutil, subprocess, zipfile
from pathlib import Path
from prepare_runtime import external, digest

JAVAC = Path('C:/Program Files/Microsoft/jdk-21.0.10.7-hotspot/bin/javac.exe')
MAPPED = Path('D:/MC/skycore-build/build/moddev/artifacts/neoforge-21.1.265.jar')
SOURCES = Path(__file__).resolve().parent / 'java'

def build(directory: Path) -> None:
    directory = external(directory)
    scope = json.loads((directory / 'scope.json').read_text(encoding='utf-8'))
    game = directory / 'game'
    classes = directory / 'qa-fixture/classes'
    classes.mkdir(parents=True, exist_ok=True)
    jars = [MAPPED] + sorted((game / 'mods').glob('*.jar')) + sorted((game / 'libraries').rglob('*.jar'))
    jars += [Path(line) for line in Path('D:/MC/skycore-build/build/moddev/gameTestServerLegacyClasspath.txt').read_text(encoding='utf-8').splitlines() if line.endswith('.jar')]
    jars = [p for p in jars if not p.name.startswith('skypack-review-qa')]
    sources = sorted(SOURCES.rglob('*.java'))
    arguments = ['--release', '21', '-proc:none', '-encoding', 'UTF-8', '-sourcepath', '', '-classpath', ';'.join(p.as_posix() for p in jars), '-d', classes.as_posix()]
    arguments.extend(p.as_posix() for p in sources)
    argsfile = directory / 'qa-fixture/javac.args'
    argsfile.write_text('\n'.join(json.dumps(s) for s in arguments) + '\n', encoding='utf-8')
    with (directory / 'qa-fixture/compile.log').open('w', encoding='utf-8') as log:
        subprocess.run([str(JAVAC), '@' + str(argsfile)], stdout=log, stderr=subprocess.STDOUT, check=True)
    target = game / 'mods/skypack-review-qa-0.0.1.jar'
    history = directory / 'qa-fixture/history'
    history.mkdir(parents=True, exist_ok=True)
    previous = directory / 'qa-fixture/manifest.json'
    if target.exists():
        old_hash = digest(target)
        archive = history / (old_hash + '.jar')
        if not archive.exists(): shutil.copy2(target, archive)
        if previous.exists():
            shutil.copy2(previous, history / (old_hash + '.json'))
    toml = 'modLoader="javafml"\nloaderVersion="[4,)"\nlicense="MIT"\n[[mods]]\nmodId="skypack_review_qa"\nversion="0.0.1"\ndisplayName="External Review QA Fixture"\n[[dependencies.skypack_review_qa]]\nmodId="skycore"\ntype="required"\nversionRange="[0.2.0,)"\nordering="AFTER"\nside="SERVER"\n'
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as jar:
        jar.writestr('META-INF/neoforge.mods.toml', toml)
        for path in sorted(classes.rglob('*.class')):
            jar.write(path, path.relative_to(classes).as_posix())
    manifest = {'jar': str(target), 'sha256': digest(target), 'candidate_sha256': scope['candidate_sha256'],
                'sources': [{'file': str(p.relative_to(SOURCES)), 'sha256': digest(p)} for p in sources],
                'scope': 'QA-only mod in an external server; native portals, dropper and hopper; no core ticks called or progress injected'}
    (directory / 'qa-fixture/manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    shutil.copy2(target, history / (manifest['sha256'] + '.jar'))
    (history / (manifest['sha256'] + '.json')).write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'qa_fixture_sha256': manifest['sha256'], 'candidate_sha256': scope['candidate_sha256']}))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    build(parser.parse_args().directory)
