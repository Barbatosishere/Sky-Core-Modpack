"""Operate only the visible Minecraft window belonging to an explicitly supplied PID."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import shutil
import time

from PIL import ImageGrab

USER = ctypes.WinDLL('user32', use_last_error=True)
KERNEL = ctypes.WinDLL('kernel32', use_last_error=True)
USER.SetProcessDPIAware()
USER.GetForegroundWindow.restype = wintypes.HWND
USER.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
USER.GetWindowThreadProcessId.restype = wintypes.DWORD
USER.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
USER.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
USER.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
USER.SetForegroundWindow.argtypes = [wintypes.HWND]
USER.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
USER.IsWindowVisible.argtypes = [wintypes.HWND]
USER.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
USER.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
USER.BringWindowToTop.argtypes = [wintypes.HWND]
USER.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
INPUT_WINDOW = None
TARGETED_INPUT = False


def key_event(code: int, released: bool = False) -> None:
    # Send directly to the verified window: a Chinese IME consumes injected
    # letter keys before GLFW sees them. Preserve the real physical scan code.
    scan = USER.MapVirtualKeyW(code, 0)
    if code == 0x11 and not TARGETED_INPUT:  # OS modifier state for foreground input.
        USER.keybd_event(code, scan, 2 if released else 0, 0)
        return
    if INPUT_WINDOW is None:
        raise RuntimeError('No verified input window')
    flags = 1 | (scan << 16) | (0xC0000000 if released else 0)
    USER.PostMessageW(INPUT_WINDOW, 0x0101 if released else 0x0100, code, flags)


def windows(pid: int) -> list[dict]:
    found = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def visit(hwnd, _):
        owner = wintypes.DWORD()
        USER.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value != pid or not USER.IsWindowVisible(hwnd):
            return True
        title = ctypes.create_unicode_buffer(1024)
        USER.GetWindowTextW(hwnd, title, len(title))
        rect, client = wintypes.RECT(), wintypes.RECT()
        USER.GetWindowRect(hwnd, ctypes.byref(rect))
        USER.GetClientRect(hwnd, ctypes.byref(client))
        if client.right > 100 and client.bottom > 100:
            found.append({'hwnd': int(hwnd), 'pid': pid, 'title': title.value,
                          'rect': [rect.left, rect.top, rect.right, rect.bottom],
                          'client': [client.right, client.bottom]})
        return True

    USER.EnumWindows(visit, 0)
    return found


def focus(hwnd: int, pid: int) -> None:
    owner = wintypes.DWORD()
    USER.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
    if owner.value != pid:
        raise RuntimeError('Window ownership changed; refusing input')
    USER.ShowWindow(hwnd, 9)
    USER.SetForegroundWindow(hwnd)
    time.sleep(0.15)
    if USER.GetForegroundWindow() != hwnd:
        current = KERNEL.GetCurrentThreadId()
        foreground_thread = USER.GetWindowThreadProcessId(USER.GetForegroundWindow(), None)
        target_thread = USER.GetWindowThreadProcessId(hwnd, None)
        attached = []
        try:
            for thread in {foreground_thread, target_thread} - {current, 0}:
                if USER.AttachThreadInput(current, thread, True):
                    attached.append(thread)
            USER.BringWindowToTop(hwnd)
            USER.SetForegroundWindow(hwnd)
        finally:
            for thread in attached:
                USER.AttachThreadInput(current, thread, False)
        time.sleep(0.15)
    if USER.GetForegroundWindow() != hwnd:
        raise RuntimeError('Minecraft is not foreground; refusing input to other applications')


def main() -> None:
    global INPUT_WINDOW, TARGETED_INPUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--targeted-messages', action='store_true',
                        help='Send messages only to the verified game HWND; capture with Minecraft F2 instead of the desktop')
    commands = parser.add_subparsers(dest='action', required=True)
    commands.add_parser('status')
    capture = commands.add_parser('capture')
    capture.add_argument('output', type=Path)
    click = commands.add_parser('click')
    click.add_argument('x', type=int)
    click.add_argument('y', type=int)
    click.add_argument('--right', action='store_true')
    click.add_argument('--count', type=int, default=1)
    click.add_argument('--interval', type=float, default=0.12)
    key = commands.add_parser('key')
    key.add_argument('name', choices=['escape', 'enter', 'tab', 'space', 'inventory', 'chat', 'f2', 'f3', 'f11', 'backspace', 'select_all',
                                     'jei_recipes', 'jei_uses', 'sneak_down', 'sneak_up', 'swap_hands'] + [f'slot{i}' for i in range(1, 10)])
    text = commands.add_parser('text')
    text.add_argument('value')
    command = commands.add_parser('command')
    command.add_argument('value', help='A local QA administration command beginning with /')
    args = parser.parse_args()
    candidates = windows(args.pid)
    if not candidates:
        raise RuntimeError('No visible Minecraft window for the specified PID')
    window = max(candidates, key=lambda w: w['client'][0] * w['client'][1])
    if 'Minecraft' not in window['title']:
        raise RuntimeError('Specified PID does not own a Minecraft window')
    hwnd = window['hwnd']
    if args.action == 'status':
        print(json.dumps(window, ensure_ascii=False))
        return
    TARGETED_INPUT = args.targeted_messages
    if not TARGETED_INPUT:
        focus(hwnd, args.pid)
    INPUT_WINDOW = hwnd
    if args.action == 'capture':
        args.output.parent.mkdir(parents=True, exist_ok=True)
        if TARGETED_INPUT:
            screenshots = Path(__file__).resolve().parents[1] / 'minecraft/screenshots'
            before = set(screenshots.glob('*.png'))
            key_event(0x71)
            time.sleep(0.05)
            key_event(0x71, True)
            for _ in range(40):
                time.sleep(0.1)
                new = set(screenshots.glob('*.png')) - before
                if new:
                    source = max(new, key=lambda p: p.stat().st_mtime_ns)
                    # The game writes asynchronously; verify it has finished before copying.
                    from PIL import Image
                    try:
                        with Image.open(source) as screenshot:
                            screenshot.load()
                    except OSError:
                        continue
                    shutil.copy2(source, args.output)
                    print(json.dumps({'game_f2_source': str(source), 'output': str(args.output.resolve())}))
                    return
            raise RuntimeError('No completed Minecraft F2 screenshot; refusing desktop fallback')
        # PrintWindow can return a stale OpenGL/DWM frame after a JVM restart.
        # Capture only this verified foreground window's visible client area.
        point = wintypes.POINT(0, 0)
        USER.ClientToScreen(hwnd, ctypes.byref(point))
        if USER.GetForegroundWindow() != hwnd:
            raise RuntimeError('Foreground changed before the frame capture')
        ImageGrab.grab(bbox=(point.x, point.y, point.x + window['client'][0], point.y + window['client'][1])).save(args.output)
        print(str(args.output.resolve()))
    elif args.action == 'click':
        if not (0 <= args.x < window['client'][0] and 0 <= args.y < window['client'][1]):
            raise ValueError('Click must stay inside the Minecraft client area')
        point = wintypes.POINT(args.x, args.y)
        if TARGETED_INPUT:
            position = args.x | (args.y << 16)
            USER.PostMessageW(hwnd, 0x0200, 0, position)  # WM_MOUSEMOVE
        else:
            USER.ClientToScreen(hwnd, ctypes.byref(point))
            USER.SetCursorPos(point.x, point.y)
        time.sleep(0.05)
        if not 1 <= args.count <= 64 or not 0.05 <= args.interval <= 2:
            raise ValueError('Use 1..64 bounded clicks at intervals of 0.05..2 seconds')
        for index in range(args.count):
            if not TARGETED_INPUT and USER.GetForegroundWindow() != hwnd:
                raise RuntimeError('Foreground changed; stopping repeated clicks')
            if TARGETED_INPUT:
                USER.PostMessageW(hwnd, 0x0204 if args.right else 0x0201, 2 if args.right else 1, position)
            else:
                USER.mouse_event(0x0008 if args.right else 0x0002, 0, 0, 0, 0)
            time.sleep(0.05)
            if TARGETED_INPUT:
                USER.PostMessageW(hwnd, 0x0205 if args.right else 0x0202, 0, position)
            else:
                USER.mouse_event(0x0010 if args.right else 0x0004, 0, 0, 0, 0)
            if index + 1 < args.count:
                time.sleep(args.interval)
    elif args.action == 'key':
        if args.name == 'select_all':
            key_event(0x11)
            key_event(0x41)
            key_event(0x41, True)
            key_event(0x11, True)
            print(json.dumps({'action': args.action, 'pid': args.pid}))
            return
        code = 0x30 + int(args.name[-1]) if args.name.startswith('slot') else {'escape': 0x1B, 'enter': 0x0D, 'tab': 0x09, 'space': 0x20,
                'inventory': 0x45, 'chat': 0x54, 'f2': 0x71, 'f3': 0x72,
                'f11': 0x7A, 'backspace': 0x08, 'jei_recipes': 0x52, 'jei_uses': 0x55,
                'sneak_down': 0x10, 'sneak_up': 0x10, 'swap_hands': 0x46}[args.name]
        if args.name != 'sneak_up':
            key_event(code)
            time.sleep(0.05)
        if args.name != 'sneak_down':
            key_event(code, True)
    elif args.action == 'text':
        for char in args.value:
            USER.PostMessageW(hwnd, 0x0102, ord(char), 0)  # WM_CHAR to the verified window only
    elif args.action == 'command':
        if not args.value.startswith('/') or '\n' in args.value or '\r' in args.value:
            raise ValueError('Use one game command, not a chat message')
        key_event(0x54)
        time.sleep(0.05)
        key_event(0x54, True)
        time.sleep(0.25)
        for char in args.value:
            USER.PostMessageW(hwnd, 0x0102, ord(char), 0)
        time.sleep(0.25)
        if not TARGETED_INPUT and USER.GetForegroundWindow() != hwnd:
            raise RuntimeError('Foreground changed before command submission')
        key_event(0x0D)
        time.sleep(0.05)
        key_event(0x0D, True)
        time.sleep(0.3)
    print(json.dumps({'action': args.action, 'pid': args.pid}, ensure_ascii=False))


if __name__ == '__main__':
    main()
