"""Stable-source preflight for the aligned monthly retrospective updater."""
from pathlib import Path

from hydro_ops.forcing.aligned_nrt import dependencies
from hydro_ops.forcing.prism_maturity import release_ready


def stable_dependencies(root, baseline, start, days, *, prism_root=None):
    """Apply maturity to every constraint window and thermal halo, not age alone."""
    baselines, targets = dependencies(root, baseline, start, days, prism_root=prism_root)
    unavailable = [str(p) for p in targets if not release_ready(p, 'retro')]
    if unavailable:
        raise ValueError('Stable PRISM context unavailable: ' + ', '.join(unavailable))
    return baselines, targets


def release_receipts(targets):
    return [Path(p).with_suffix('.release.json') for p in targets]
