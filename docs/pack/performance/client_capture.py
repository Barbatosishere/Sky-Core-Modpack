"""Capture a Prism client launch, QA world entry, and normal exit on Windows."""

import argparse
import csv
import ctypes
from ctypes import wintypes
import datetime
import io
import json
import re
import subprocess
import sys
import time
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageGrab

from client_setup import JAVA, QA, PRISM, ROOT, write_json

sys.path.insert(0, str(ROOT / 'tools'))
import client_window as window

USER = window.USER
KERNEL = window.KERNEL
USER.SwitchToThisWindow.argtypes = (wintypes.HWND, wintypes.BOOL)
USER.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                             ctypes.c_int, ctypes.c_int, wintypes.UINT)
USER.WindowFromPoint.argtypes = (wintypes.POINT,)
USER.WindowFromPoint.restype = wintypes.HWND
USER.GetAncestor.argtypes = (wintypes.HWND, wintypes.UINT)
USER.GetAncestor.restype = wintypes.HWND
KERNEL.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
KERNEL.OpenProcess.restype = wintypes.HANDLE
KERNEL.CloseHandle.argtypes = (wintypes.HANDLE,)
KERNEL.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
KERNEL.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
KERNEL.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
PRISM_EXE = ROOT.parent.parent / 'PrismLauncher/prismlauncher.exe'
REFERENCES = QA / 'runs/trial-direct'
FRAME_INTERVAL = 1 / 60


def game_window(pid):
    if pid:
        candidates = window.windows(pid)
        return candidates[0] if candidates else None
    return None


def process_id(launcher):
    query = (f'Get-CimInstance Win32_Process -Filter "ParentProcessId={launcher} AND Name=\'javaw.exe\'" | '
             'Where-Object CommandLine -Like "*org.prismlauncher.EntryPoint*" | Select-Object -ExpandProperty ProcessId')
    output = subprocess.check_output(['powershell.exe', '-NoProfile', '-Command', query],
                                     creationflags=subprocess.CREATE_NO_WINDOW, text=True).strip()
    if output:
        return int(output)
    return None


def process_start(handle):
    clock_before = time.perf_counter_ns()
    wall = time.time_ns()
    clock_after = time.perf_counter_ns()
    created, exited, kernel, user = (wintypes.FILETIME() for _ in range(4))
    if not KERNEL.GetProcessTimes(handle, ctypes.byref(created), ctypes.byref(exited),
                                  ctypes.byref(kernel), ctypes.byref(user)):
        raise ctypes.WinError(ctypes.get_last_error())
    creation_ns = ((created.dwHighDateTime << 32) + created.dwLowDateTime - 116444736000000000) * 100
    return creation_ns - wall + (clock_before + clock_after) // 2, creation_ns, clock_after - clock_before


class Capture:
    def __init__(self, output, info, journal):
        self.output = output
        self.hwnd = info['hwnd']
        self.journal = journal
        self.index = 0
        self.archive = ZipFile(output / 'frames.zip', 'w')
        self.file = (output / 'frames.csv').open('w', newline='', encoding='utf-8')
        self.frames = csv.writer(self.file)
        self.frames.writerow(['frame', 'begin_ns', 'end_ns', 'stage'])
        self.last_focus = 0
        self.next_frame = 0
        self.stage = 'main-menu'
        self.first_hud = None
        self.sample_box = (408, 572, 850, 682)
        if info['client'] != [1280, 800]:
            raise ValueError(f'Expected a 1280×800 client, observed {info["client"]}')
        self.refs = {}
        for key, bounds in {'menu': (502, 344, 778, 398), 'select': (540, 20, 735, 51),
                            'experiment': (215, 146, 1061, 177), 'play': (365, 686, 608, 705),
                            'pause': (474, 580, 805, 612), 'inventory': (55, 6, 99, 48)}.items():
            ref = Image.open(REFERENCES / f'{key}.png').convert('RGB').crop(bounds)
            self.refs[key] = (bounds, np.asarray(ref, dtype=np.int16))
        window.INPUT_WINDOW = self.hwnd

    def mark(self, label, timestamp=None, **extras):
        value = time.perf_counter_ns() if timestamp is None else timestamp
        self.journal.write(json.dumps({'event': label, 'ns': value, 'frame': self.index, **extras}) + '\n')
        self.journal.flush()
        return value

    def foreground(self):
        if USER.GetForegroundWindow() != self.hwnd:
            now = time.monotonic()
            if now - self.last_focus > .5:
                USER.SwitchToThisWindow(self.hwnd, True)
                self.last_focus = now
                self.mark('foreground-request', stage=self.stage)
                if self.stage == 'menu' and USER.GetForegroundWindow() != self.hwnd:
                    self.focus_title_bar()
            return False
        return True

    def focus_title_bar(self):
        rectangle = wintypes.RECT()
        if not USER.GetWindowRect(self.hwnd, ctypes.byref(rectangle)):
            return
        point = wintypes.POINT(rectangle.left + 200, rectangle.top + 17)
        if point.y >= self.point(0, 0)[1]:
            return
        USER.SetWindowPos(self.hwnd, -1, 0, 0, 0, 0, 0x13)
        try:
            if USER.GetAncestor(USER.WindowFromPoint(point), 2) == self.hwnd:
                USER.SetCursorPos(point.x, point.y)
                USER.mouse_event(2, 0, 0, 0, 0)
                time.sleep(.04)
                USER.mouse_event(4, 0, 0, 0, 0)
        finally:
            USER.SetWindowPos(self.hwnd, -2, 0, 0, 0, 0, 0x13)

    def point(self, x, y):
        point = wintypes.POINT(x, y)
        if not USER.ClientToScreen(self.hwnd, ctypes.byref(point)):
            raise RuntimeError('Minecraft window is gone')
        return point.x, point.y

    def frame(self):
        time.sleep(max(0, self.next_frame - time.monotonic()))
        self.next_frame = time.monotonic() + FRAME_INTERVAL
        if not self.foreground():
            return None, None
        x, y = self.point(0, 0)
        begin = time.perf_counter_ns()
        image = ImageGrab.grab(bbox=(x, y, x + 1280, y + 800))
        end = time.perf_counter_ns()
        if USER.GetForegroundWindow() != self.hwnd:
            return None, None
        self.index += 1
        buffer = io.BytesIO()
        image.resize((640, 400), Image.Resampling.BILINEAR).save(buffer, 'JPEG', quality=82)
        self.archive.writestr(f'{self.index:06d}.jpg', buffer.getvalue())
        self.frames.writerow([self.index, begin, end, self.stage])
        return image, (begin + end) // 2

    def match(self, image, name):
        bounds, reference = self.refs[name]
        actual = np.asarray(image.crop(bounds), dtype=np.int16)
        if name in ('select', 'experiment', 'pause'):
            bright = reference.min(axis=2) > 218
            return (actual.min(axis=2)[bright] > 185).mean() > .93
        return np.abs(actual - reference).mean() < (18 if name == 'play' else 13)

    def wait(self, name, seconds=180):
        self.stage = name
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            image, timestamp = self.frame()
            if image is not None and self.match(image, name):
                image.save(self.output / f'{name}-{self.index}.png')
                return timestamp
        raise TimeoutError(f'Timed out waiting for {name}')

    def click(self, x, y, label):
        if not self.foreground():
            raise RuntimeError(f'Minecraft lost focus before {label}')
        USER.SetCursorPos(*self.point(x, y))
        time.sleep(.065)
        if not self.foreground():
            raise RuntimeError(f'Minecraft lost focus before {label}')
        timestamp = time.perf_counter_ns()
        USER.mouse_event(2, 0, 0, 0, 0)
        self.mark(label, timestamp, x=x, y=y)
        time.sleep(.035)
        USER.mouse_event(4, 0, 0, 0, 0)
        return timestamp

    def tap(self, key):
        if not self.foreground():
            raise RuntimeError('Minecraft lost focus before a key press')
        window.key_event(key)
        time.sleep(.065)
        window.key_event(key, True)

    def world(self, logfile, fresh):
        self.stage = 'opening-world'
        offset = logfile.stat().st_size if logfile.exists() else 0
        t2 = self.click(396, 675, 't2')
        t3 = t4 = None
        next_log = next_move = time.perf_counter_ns()
        pending = b''
        held_until = None
        confirmed = False
        previous = None
        last_move = None
        deadline = time.monotonic() + 190
        self.mark('latest-log-offset', offset=offset)
        while time.monotonic() < deadline and (t3 is None or t4 is None):
            now = time.perf_counter_ns()
            if held_until and now >= held_until:
                window.key_event(0x57, True)
                held_until = None
            if t4 is None and now >= next_log:
                with logfile.open('rb') as stream:
                    stream.seek(offset)
                    lines = pending + stream.read()
                    line_offset = offset - len(pending)
                    offset = stream.tell()
                complete, line_end, pending = lines.rpartition(b'\n')
                if not line_end:
                    pending = lines
                match = re.search(rb'^.*Starting JEI took [^\r\n]+', complete, re.M)
                if match:
                    t4 = self.mark('t4', line=match[0].decode('utf-8', errors='replace'),
                                   log_byte=line_offset + match.start())
                next_log = now + 20_000_000
            image, timestamp = self.frame()
            if image is None:
                continue
            if not confirmed and self.match(image, 'experiment'):
                self.click(880, 469, 'confirm-experimental-world')
                confirmed = True
                continue
            if self.match(image, 'pause'):
                self.mark('unexpected-pause')
                self.tap(0x1B)
                continue
            hud = self.match(image, 'play')
            if hud:
                scene = np.asarray(image.crop(self.sample_box).resize((110, 28)), dtype=np.int16)
                if self.first_hud is None:
                    self.first_hud = self.mark('first-hud', timestamp)
                    image.save(self.output / 'first-hud.png')
                if last_move and previous is not None and np.abs(scene - previous).mean() > 6 and t3 is None:
                    t3 = self.mark('t3', timestamp, preceding_key_ns=last_move)
                    image.save(self.output / 'first-movement.png')
                previous = scene
            if (confirmed or not fresh or hud) and t3 is None and now >= next_move and not held_until:
                last_move = self.mark('move-down')
                window.key_event(0x57)
                held_until = last_move + 90_000_000
                next_move += 250_000_000
                if next_move <= last_move:
                    next_move = last_move + 250_000_000
        if held_until:
            window.key_event(0x57, True)
        if t3 is None or t4 is None:
            raise TimeoutError(f'Missing world-entry evidence: t3={t3}, t4={t4}')
        return t2, t3, t4

    def evidence(self, name):
        self.stage = name
        image, _ = self.frame()
        if image is None:
            raise RuntimeError(f'Minecraft lost focus at {name}')
        image.save(self.output / f'{name}.png')

    def play_and_save(self, logfile, fresh):
        t1 = self.mark('t1', self.wait('menu', 300))
        time.sleep(.6)
        self.click(640, 370, 'singleplayer')
        self.wait('select', 15)
        time.sleep(.25)
        self.click(405, 194, 'select-qa-row')
        t2, t3, t4 = self.world(logfile, fresh)
        self.evidence('playable')
        self.tap(0x45)
        time.sleep(.3)
        self.evidence('inventory')
        self.click(1062, 748, 'jei-search')
        time.sleep(.3)
        if not fresh:
            self.tap(0x23)
            for attempt in range(24):
                window.key_event(0x08)
                window.key_event(0x08, True)
            time.sleep(.25)
        for char in '@minecraft stone':
            USER.PostMessageW(self.hwnd, 0x0102, ord(char), 0)
            time.sleep(.025)
        time.sleep(.4)
        self.evidence('jei-search')
        image = Image.open(self.output / 'jei-search.png')
        top = 188 if np.asarray(image.crop((1060, 12, 1180, 70))).mean() > 145 else 108
        recipe_bounds = (730, 332, 819, 416)
        recipe_ref = np.asarray(Image.open(QA / 'runs/client-b2/stone-recipe.png').crop(recipe_bounds), dtype=np.int16)
        for position in (top, 188 if top == 108 else 108):
            self.click(965, position, 'stone-recipe')
            time.sleep(.45)
            self.evidence('stone-recipe')
            with Image.open(self.output / 'stone-recipe.png') as result:
                recipe = np.asarray(result.crop(recipe_bounds), dtype=np.int16)
            if np.abs(recipe - recipe_ref).mean() < 9:
                self.mark('stone-recipe-verified')
                break
            if position == 108:
                with Image.open(self.output / 'stone-recipe.png') as result:
                    arrow = np.asarray(result.crop((950, 114, 978, 139)))
                if arrow.mean() > 85:
                    self.click(1238, 126, 'return-jei-first-page')
                    time.sleep(.25)
        else:
            self.mark('stone-recipe-unverified')
        if not fresh:
            self.mark('reopen-world-and-recipe-captured')
        self.tap(0x1B)
        if not fresh:
            time.sleep(.4)
            for attempt in range(3):
                image, _ = self.frame()
                if image is not None and self.match(image, 'inventory'):
                    break
                self.tap(0x45)
                time.sleep(.45)
            self.evidence('reopen-inventory')
            self.click(75, 26, 'open-quest-book')
            time.sleep(.65)
            self.evidence('quest-book')
        self.stage = 'pause'
        for attempt in range(6):
            image, _ = self.frame()
            if image is not None and self.match(image, 'pause'):
                image.save(self.output / 'pre-save.png')
                break
            self.tap(0x1B)
            time.sleep(.30)
        else:
            self.wait('pause', 5)
        self.click(640, 594, 'save-and-quit-to-title')
        try:
            self.wait('menu', 65)
        except TimeoutError:
            self.mark('save-timeout')
        else:
            time.sleep(.6)
            self.click(790, 624, 'quit-game')
        return [t1, t2, t3, t4]

    def close(self):
        self.archive.close()
        self.file.close()


def run(label, launcher, attach, reopen):
    game = PRISM / 'instances' / label / 'minecraft'
    if not (game / 'saves/perf-qa/level.dat').is_file():
        raise FileNotFoundError(f'QA fixture missing for {label}')
    output = QA / 'runs' / label
    if output.exists():
        output = output.with_name(f'{output.name}-{datetime.datetime.now():%H%M%S}')
    output.mkdir(parents=True)
    logfile = game / 'logs/latest.log'
    request = time.perf_counter_ns()
    if not attach:
        if process_id(launcher):
            raise RuntimeError('A Prism game JVM is already running')
        request = time.perf_counter_ns()
        subprocess.Popen([str(PRISM_EXE), '--launch', f'perf-qa-{label}', '--offline', 'SkyQaAlpha'],
                         creationflags=subprocess.CREATE_NO_WINDOW)
    deadline = time.monotonic() + 60
    pid = attach
    info = None
    while time.monotonic() < deadline:
        pid = pid or process_id(launcher)
        info = game_window(pid)
        if info and 'Minecraft' in info['title']:
            break
        time.sleep(.04 if pid else .1)
    else:
        raise RuntimeError('No Prism Minecraft window appeared')
    handle = KERNEL.OpenProcess(0x101001, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    t0, utc, calibration_ns = process_start(handle)
    observed = time.perf_counter_ns()
    with (output / 'events.jsonl').open('w', encoding='utf-8') as journal:
        capture = Capture(output, info, journal)
        try:
            capture.mark('prism-request', request)
            capture.mark('t0', t0, creation_utc_ns=utc, calibration_ns=calibration_ns)
            capture.mark('jvm-window-observed', observed, pid=pid, window=info)
            timeline = capture.play_and_save(logfile, not reopen)
            code = wintypes.DWORD(259)
            deadline = time.monotonic() + (45 if 'quit-game' in (output / 'events.jsonl').read_text(encoding='utf-8') else 0)
            while code.value == 259 and time.monotonic() < deadline:
                if not KERNEL.GetExitCodeProcess(handle, ctypes.byref(code)):
                    raise ctypes.WinError(ctypes.get_last_error())
                time.sleep(.05)
            if code.value == 259:
                KERNEL.GetExitCodeProcess(handle, ctypes.byref(code))
            forced = code.value == 259
            if forced:
                for attempt in range(1, 3):
                    with (output / f'save-threads-{attempt}.txt').open('wb') as dump:
                        subprocess.run([str(JAVA / 'bin/jcmd.exe'), str(pid), 'Thread.print', '-l'], stdout=dump,
                                       stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW, timeout=20)
                    time.sleep(2)
                capture.mark('forced-cleanup-after-timeout')
                if not KERNEL.TerminateProcess(handle, 124):
                    raise ctypes.WinError(ctypes.get_last_error())
                time.sleep(.4)
                KERNEL.GetExitCodeProcess(handle, ctypes.byref(code))
            capture.mark('jvm-exit', code=code.value)
            write_json(output / 'timing.json', {'pid': pid, 'exit_code': code.value, 'forced': forced, 't0_ns': t0,
                       'started_utc': datetime.datetime.fromtimestamp(utc / 1e9, datetime.UTC).isoformat(),
                       **{f't{index}_ns': value for index, value in enumerate(timeline, start=1)}})
        finally:
            capture.close()
            KERNEL.CloseHandle(handle)
            for relative in ('logs/latest.log', 'logs/debug.log', 'logs/kubejs/server.log', 'gc.log'):
                source = game / relative
                if source.is_file():
                    (output / source.name).write_bytes(source.read_bytes())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('label', choices=['trial-prism', 'client-b1', 'client-b2', 'client-b3', 'client-b4', 'client-b5',
                                          'client-b6', 'client-b2-reopen', 'client-b3-reopen', 'client-b4-reopen',
                                          'client-b5-reopen', 'client-b6-reopen'])
    parser.add_argument('--launcher', type=int, required=True)
    parser.add_argument('--attach', type=int)
    parser.add_argument('--reopen', action='store_true')
    args = parser.parse_args()
    run(args.label, args.launcher, args.attach, args.reopen)
