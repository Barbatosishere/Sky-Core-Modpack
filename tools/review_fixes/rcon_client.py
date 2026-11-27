"""Loopback RCON with response framing and an audit trail; never logs its QA password."""
import json, socket, struct
from datetime import datetime, timezone
from pathlib import Path
from prepare_runtime import external

def command(directory: Path, value: str) -> str:
    directory = external(directory)
    scope = json.loads((directory / 'scope.json').read_text(encoding='utf-8'))
    port = int(scope['rcon_port'])
    secret = (directory / 'rcon-password.txt').read_text(encoding='ascii').strip()
    def packet(identifier, kind, text):
        raw = struct.pack('<ii', identifier, kind) + text.encode('utf-8') + b'\0\0'
        return struct.pack('<i', len(raw)) + raw
    with socket.create_connection(('127.0.0.1', port), timeout=10) as connection:
        connection.settimeout(25)
        def exact(size):
            data = b''
            while len(data) < size:
                piece = connection.recv(size - len(data))
                if not piece:
                    raise ConnectionError('QA RCON closed during a response')
                data += piece
            return data
        def receive():
            size = struct.unpack('<i', exact(4))[0]
            if not 10 <= size <= 4194304:
                raise ValueError('Invalid QA RCON frame size')
            raw = exact(size)
            return *struct.unpack('<ii', raw[:8]), raw[8:-2]
        connection.sendall(packet(11, 3, secret))
        while True:
            identifier, kind, _ = receive()
            if identifier == -1:
                raise PermissionError('QA RCON authentication failed')
            if kind == 2:
                break
        connection.sendall(packet(12, 2, value))
        identifier, _, first = receive()
        if identifier != 12:
            raise ValueError('Unexpected first QA RCON response identifier')
        # A second read-only empty command acts as a response boundary for multi-frame JSON.
        pieces = [first]
        if value.strip() != 'stop':
            connection.sendall(packet(13, 2, ''))
            while True:
                identifier, _, raw = receive()
                if identifier == 13:
                    break
                if identifier != 12:
                    raise ValueError('Unexpected QA RCON response identifier')
                pieces.append(raw)
    text = b''.join(pieces).decode('utf-8', errors='replace')
    with (directory / 'rcon-commands.jsonl').open('a', encoding='utf-8') as audit:
        audit.write(json.dumps({'at_utc': datetime.now(timezone.utc).isoformat(), 'port': port,
                                'command': value, 'response': text}, ensure_ascii=False) + '\n')
    return text

if __name__ == '__main__':
    import argparse, sys
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('command')
    args = parser.parse_args()
    print(command(args.directory, args.command))
