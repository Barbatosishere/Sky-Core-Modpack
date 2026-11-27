"""Install the pinned reviewed 0.1.1 release after a complete verified instance backup."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]
RELEASE = Path('E:/mods/Sky Core/dist/entropy-core-step-6')
NAME = 'skycore-0.1.1-neoforge-1.21.1.jar'
EXPECTED = 'db8a9ea155ca458e20aa2be99abf7c1d16d65b7b3dc9ee5bba03d88dc9e1da69'
SIZE = 142_232
LEGACY = 'skycore-0.1.0-neoforge-1.21.1.jar'
OLD_SHA = '4f1813259d32b5f9919a100a4a50e7091a58586a64944e1c4c29889befe7b67d'
BACKUPS = Path('D:/MC/skycore-build/pack-entropy-step7-backup')


def digest(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def stopped() -> None:
    # Never emit account-bearing process command lines.
    script = "Get-CimInstance Win32_Process -Filter \"Name='java.exe' OR Name='javaw.exe'\" | Where-Object { $_.CommandLine -match 'org.prismlauncher.EntryPoint|BootstrapLauncher|minecraft.client.main|forgewrapper.installer.Main' } | ForEach-Object { $_.ProcessId }"
    result = subprocess.run(['powershell', '-NoProfile', '-Command', script], check=True, capture_output=True, text=True)
    if result.stdout.strip():
        raise RuntimeError('Stop Minecraft before installation; active PIDs: ' + result.stdout.strip())


def main() -> None:
    release = RELEASE.resolve(strict=True)
    for entry in (release / 'SHA256SUMS').read_text(encoding='utf-8').splitlines():
        expected, name = entry.split(None, 1)
        target = (release / name.strip().lstrip('*')).resolve(strict=True)
        if not target.is_relative_to(release) or digest(target) != expected:
            raise ValueError('Published manifest mismatch: ' + target.name)
    source = release / NAME
    if source.stat().st_size != SIZE or digest(source) != EXPECTED:
        raise ValueError('Release differs from the reviewed handover')
    if digest(release / 'entropy-shelter.v1.json') != digest(ROOT / 'docs/pack/skycore-entropy-shelter.v1.json'):
        raise ValueError('Pack contract differs from the release')
    with zipfile.ZipFile(source) as jar:
        meta = tomllib.loads(jar.read('META-INF/neoforge.mods.toml').decode('utf-8-sig'))
        if not any(m['modId'] == 'skycore' and m['version'] == '0.1.1' for m in meta['mods']):
            raise ValueError('Unexpected published mod ID/version')
        if any('/qa/' in n or '/gametest/' in n.lower() or n.startswith(('META-INF/jarjar/', 'data/skycore/recipe/')) for n in jar.namelist()):
            raise ValueError('Release leaks QA, nested dependencies or pack-owned recipes')
    stopped()
    mods = (ROOT / 'minecraft/mods').resolve(strict=True)
    installed = []
    for path in mods.glob('*.jar'):
        with zipfile.ZipFile(path) as jar:
            for metadata in ('META-INF/neoforge.mods.toml', 'META-INF/mods.toml'):
                if metadata in jar.namelist():
                    data = tomllib.loads(jar.read(metadata).decode('utf-8-sig'))
                    if any(m.get('modId') == 'skycore' for m in data.get('mods', [])):
                        installed.append(path)
                    break
    destination = mods / NAME
    if installed == [destination] and digest(destination) == EXPECTED:
        print('Pinned 0.1.1 already installed; no changes')
        return
    if len(installed) != 1 or installed[0].name != LEGACY or digest(installed[0]) != OLD_SHA:
        raise ValueError('Only verified original 0.1.0 can be upgraded automatically')
    if destination.exists():
        raise FileExistsError('Refusing to overwrite destination')
    backup = BACKUPS / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup.mkdir(parents=True, exist_ok=False)
    if backup.resolve().is_relative_to(ROOT):
        raise ValueError('Backup must be outside the instance')
    files = sorted(p for p in ROOT.rglob('*') if p.is_file())
    if any(p.is_symlink() or any(q.is_junction() for q in p.parents if q.is_relative_to(ROOT)) for p in files):
        raise ValueError('Review reparse points before backup')
    manifest = {}
    archive = backup / 'instance.zip'
    print(f'Complete instance backup: {backup}', flush=True)
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_STORED, allowZip64=True) as jar:
        for path in files:
            name = path.relative_to(ROOT).as_posix()
            state, size = hashlib.sha256(), 0
            with path.open('rb') as src, jar.open(name, 'w', force_zip64=True) as dst:
                while chunk := src.read(1024 * 1024):
                    state.update(chunk)
                    size += len(chunk)
                    dst.write(chunk)
            manifest[name] = {'sha256': state.hexdigest(), 'bytes': size}
    for path in files:
        if digest(path) != manifest[path.relative_to(ROOT).as_posix()]['sha256']:
            raise RuntimeError('Source changed during backup: ' + str(path))
    with zipfile.ZipFile(archive) as jar:
        for info in jar.infolist():
            with jar.open(info) as stream:
                actual = hashlib.file_digest(stream, 'sha256').hexdigest()
            if actual != manifest[info.filename]['sha256']:
                raise RuntimeError('Backup entry mismatch: ' + info.filename)
    (backup / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    stopped()
    old = installed[0].resolve(strict=True)
    archived = (ROOT / 'minecraft/mods-disabled' / LEGACY).resolve()
    if not old.is_relative_to(mods) or not archived.is_relative_to((ROOT / 'minecraft/mods-disabled').resolve()):
        raise ValueError('Move must remain within the named mod directories')
    if archived.exists():
        raise FileExistsError('Refusing to overwrite archived legacy Core')
    archived.parent.mkdir(exist_ok=True)
    old.rename(archived)
    try:
        with destination.open('xb') as stream:
            stream.write(source.read_bytes())
        if digest(destination) != EXPECTED:
            raise ValueError('Installed release hash mismatch')
    except Exception:
        if destination.exists():
            destination.rename(backup / (NAME + '.failed'))
        archived.rename(old)
        raise
    receipt_path = ROOT / 'docs/pack/skycore-installation.json'
    prior = json.loads(receipt_path.read_text(encoding='utf-8'))
    (backup / 'previous-installation.json').write_text(json.dumps(prior, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    receipt = {
        'schema_version': 2, 'status': 'entropy_release_installed_runtime_qa_pending',
        'version': '0.1.1', 'source': source.as_posix(), 'file': destination.relative_to(ROOT).as_posix(),
        'bytes': SIZE, 'sha256': EXPECTED, 'installed_at_utc': datetime.now(timezone.utc).isoformat(),
        'upstream_verification': 'E:/mods/Sky Core/docs/entropy-core-step-6-verification.md',
        'backup': backup.as_posix(), 'backup_archive_sha256': digest(archive),
        'backup_file_count': len(manifest), 'backup_bytes': archive.stat().st_size, 'backup_verified_each_entry': True,
        'legacy_core_archive': archived.relative_to(ROOT).as_posix(), 'legacy_core_sha256': OLD_SHA,
        'natural_entropy_enabled': False, 'existing_saves_modified_by_installer': False, 'other_mods_modified': False,
        'rollback': 'Stop both JVMs and restore the matching full instance.zip including saves/JARs/scripts/configs/tasks. Compare against manifest before removing any newly generated files. Do not merely swap JAR or delete SavedData.'
    }
    receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Installed unique Core 0.1.1: {SIZE} bytes; SHA-256 {EXPECTED}', flush=True)
    print(f'All {len(manifest)} backup entries verified; old release archived; saves unchanged', flush=True)


if __name__ == '__main__':
    main()
