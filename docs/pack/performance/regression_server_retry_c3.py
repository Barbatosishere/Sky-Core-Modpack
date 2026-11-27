"""Re-run stone-c3 after its controller was killed mid-run.

server-reg2-stone-c3 attempt 1 was interrupted, not measured: the background shell that owned the series3 controller
(PID 35764) reached its 2 h limit and was killed at about 16:20:07 while the run was waiting for the 16:30 backup window,
taking the controller, server and client with it. No result.json was written. That directory is moved aside intact and
the label is re-run as attempt 2 through the same code path as regression_server_retry.py, which is left unmodified
because it produced the stone-c2 attempt 2 and stone-b3 evidence.
"""
import json

from regression_server_retry import BASE, RUNS, server, write_json

LABEL = 'server-reg2-stone-c3'
ARCHIVE = 'server-reg2-stone-c3-attempt1-interrupted'


def main():
    first = RUNS / LABEL
    if (first / 'result.json').is_file():
        raise RuntimeError(f'{LABEL} already has a result.json; nothing to retry')
    if first.exists():
        if (RUNS / ARCHIVE).exists():
            raise RuntimeError(f'{ARCHIVE} already exists')
        first.rename(RUNS / ARCHIVE)
        write_json(RUNS / ARCHIVE / 'retry-note.json',
                   {'label': LABEL, 'attempt': 1, 'valid': False, 'measured': False,
                    'reason': 'controller killed with its owning background shell (2 h limit) before the backup window',
                    'controller_pid': 35764, 'controller_exit_local': '2026-11-26T16:20:07',
                    'retried_as_attempt': 2})
    result = server(LABEL, 'candidate', 2)
    print(json.dumps({LABEL: result}, ensure_ascii=False), flush=True)
    print(json.dumps({'status': 'complete', 'core_sha256': BASE['core']['sha256']}), flush=True)


if __name__ == '__main__':
    main()