"""Limit repair writers per node; --tmp alone is not a consumable reservation."""
import fcntl
import os
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

GIB = 1024**3
SLOT_BYTES = 64*GIB
HEADROOM = 20*GIB


def available_slots(total):
    return max(0, min(4, (total-HEADROOM)//SLOT_BYTES))


def required_slots(command):
    """Seven-day streamed batches and their shorter boundary tails fit one slot."""
    def option(name):
        return command[command.index(name)+1] if name in command else None
    streamed = (option('--days') in tuple(str(n) for n in range(1, 8)) and option('--mode') == 'combined'
                and option('--tile-workers') in ('4', '8'))
    return 1 if streamed else 2


def reservation(total, command, explicit_budget=None):
    slots = available_slots(total)
    needed = min(slots, (explicit_budget+SLOT_BYTES-1)//SLOT_BYTES) if explicit_budget else required_slots(command)
    budget = explicit_budget or needed*SLOT_BYTES
    if needed == 0 or slots < needed or total < budget+HEADROOM:
        raise RuntimeError('Node scratch too small for bounded repair budget')
    return needed, budget


def main():
    command = sys.argv[1:]
    explicit_budget = None
    if command[:1] == ['--scratch-gib']:
        explicit_budget = int(command[1])*GIB
        if explicit_budget <= 0:
            raise ValueError('Scratch budget must be positive')
        command = command[2:]
    user, job = os.environ['SLURM_JOB_USER'], os.environ['SLURM_JOB_ID']
    if not job.isdigit() or Path(user).name != user:
        raise ValueError('Invalid SLURM scratch identity')
    scratch = Path('/scratch')/user/f'job_{job}'
    scratch.mkdir(parents=True, exist_ok=True)
    # The scheduler owns /scratch/<user>; users can write only inside job_<id>.
    # Host-keyed locks on the project filesystem also work with private /tmp.
    locks = (Path(os.environ['HYDRO_OPS_PROJECT_ROOT'])/'forcing/work/.repair-scratch-slots'
             /f'{socket.gethostname()}-{os.getuid()}')
    locks.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic()+4*3600
    needed = required_slots(command)
    budget = explicit_budget or needed*SLOT_BYTES
    handles = []
    while not handles:
        usage = shutil.disk_usage(scratch)
        slots = available_slots(usage.total)
        # Explicit budgets acquire enough shared slots; large jobs own all slots.
        needed, budget = reservation(usage.total, command, explicit_budget)
        acquired = []
        for slot in range(slots):
            candidate = (locks/f'{slot}.lock').open('a+')
            try:
                fcntl.flock(candidate, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                candidate.close()
                continue
            acquired.append(candidate)
            if len(acquired) == needed:
                break
        if len(acquired) == needed and shutil.disk_usage(scratch).free >= budget+HEADROOM:
            handles = acquired
        else:
            for candidate in acquired:
                candidate.close()
        if not handles:
            if time.monotonic() >= deadline:
                raise RuntimeError('Timed out waiting for safe node scratch capacity')
            print('Waiting for node-local repair slot/free scratch', flush=True)
            time.sleep(30)
    try:
        print(f'Scratch slots acquired: {[h.name for h in handles]}; budget GiB={budget/GIB:.0f}; free GiB={shutil.disk_usage(scratch).free/GIB:.1f}', flush=True)
        result = subprocess.run(command, check=False)
        return result.returncode
    finally:
        # Only this runner's regenerable temporary directories; accepted outputs
        # and evidence are stored in forcing/work by the child before it exits.
        for path in scratch.iterdir():
            if ((path.name in ('combined-repair', 'modern-timing') or path.name.startswith('prism-window-retiming'))
                    and path.is_dir() and not path.is_symlink()):
                shutil.rmtree(path)
        for handle in handles:
            handle.close()


if __name__ == '__main__':
    raise SystemExit(main())
